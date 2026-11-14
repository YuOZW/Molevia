from __future__ import annotations

import csv
import io
import math
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

from molecule_editor.core.models import Molecule
from molecule_editor.core.gaussian.models import FrequencyMode, SpectrumPoint, TableColumn, TableData


@dataclass(frozen=True)
class FrequencySpectrumExportBundle:
    """CSV payloads generated from one frequency spectrum view."""

    kind: str
    scale_factor: float
    table_csv: str
    sticks_csv: str
    broadened_csv: str


def frequency_modes_from_molecules(molecules: Sequence[Molecule]) -> List[FrequencyMode]:
    for mol in molecules:
        modes = frequency_modes_from_metadata(mol.metadata or {})
        if modes:
            return modes
    return []


def frequency_modes_from_metadata(metadata: dict) -> List[FrequencyMode]:
    out: List[FrequencyMode] = []
    for i, item in enumerate(metadata.get("frequencies") or [], start=1):
        if not isinstance(item, dict):
            continue
        try:
            freq = float(item.get("frequency"))
        except Exception:
            continue
        displacements = []
        for vec in item.get("displacements") or []:
            try:
                displacements.append((float(vec[0]), float(vec[1]), float(vec[2])))
            except Exception:
                continue
        out.append(
            FrequencyMode(
                index=int(item.get("index") or i),
                frequency_cm1=freq,
                ir_intensity=_float_or_none(item.get("ir_intensity")),
                raman_activity=_float_or_none(item.get("raman_activity")),
                reduced_mass=_float_or_none(item.get("reduced_mass")),
                force_constant=_float_or_none(item.get("force_constant")),
                displacements=tuple(displacements),
                summary=str(item.get("summary") or ""),
                raw=dict(item),
            )
        )
    return out



def normalized_frequency_scale_factor(scale_factor: float | None = None) -> float:
    """Return a safe positive frequency scale factor for display/export."""

    try:
        value = float(1.0 if scale_factor is None else scale_factor)
    except Exception:
        return 1.0
    if not math.isfinite(value) or value <= 0.0:
        return 1.0
    return value


def scaled_frequency_modes(modes: Sequence[FrequencyMode], scale_factor: float | None = None) -> List[FrequencyMode]:
    """Return modes with display/export frequencies multiplied by *scale_factor*.

    The original FrequencyMode objects are immutable and are often reused by
    parser metadata.  This helper keeps all intensities and displacement vectors
    intact while changing only the frequency used by tables/spectra.
    """

    factor = normalized_frequency_scale_factor(scale_factor)
    if factor == 1.0:
        return list(modes)
    return [
        FrequencyMode(
            index=m.index,
            frequency_cm1=float(m.frequency_cm1) * factor,
            ir_intensity=m.ir_intensity,
            raman_activity=m.raman_activity,
            reduced_mass=m.reduced_mass,
            force_constant=m.force_constant,
            displacements=m.displacements,
            summary=m.summary,
            raw=dict(m.raw),
        )
        for m in modes
    ]


def frequency_table_rows(modes: Sequence[FrequencyMode], scale_factor: float | None = None) -> List[dict]:
    """Rows for the frequency table, including 1.1.84 display markers."""

    factor = normalized_frequency_scale_factor(scale_factor)
    rows = []
    for m in modes:
        scaled = float(m.frequency_cm1) * factor
        imaginary = scaled < 0.0
        rows.append({
            "index": m.index,
            "frequency_cm1": m.frequency_cm1,
            "scale_factor": factor,
            "scaled_frequency_cm1": round(scaled, 3),
            "marker": "imaginary" if imaginary else "normal",
            "imaginary": imaginary,
            "ir_intensity": m.ir_intensity,
            "raman_activity": m.raman_activity,
            "reduced_mass": m.reduced_mass,
            "force_constant": m.force_constant,
        })
    return rows


def frequency_peak_to_mode_index(
    modes: Sequence[FrequencyMode],
    peak_x_cm1: float,
    *,
    scale_factor: float | None = None,
    tolerance_cm1: float = 20.0,
) -> Optional[int]:
    """Return the mode index nearest to a clicked spectrum peak."""

    factor = normalized_frequency_scale_factor(scale_factor)
    try:
        x = float(peak_x_cm1)
        tolerance = abs(float(tolerance_cm1))
    except Exception:
        return None
    best: tuple[float, int] | None = None
    for mode in modes:
        dx = abs(float(mode.frequency_cm1) * factor - x)
        if best is None or dx < best[0]:
            best = (dx, int(mode.index))
    if best is None or best[0] > tolerance:
        return None
    return best[1]

def frequency_stick_spectrum(modes: Sequence[FrequencyMode], kind: str = "ir", scale_factor: float | None = None) -> List[SpectrumPoint]:
    key = "raman" if kind.lower().startswith("raman") else "ir"
    factor = normalized_frequency_scale_factor(scale_factor)
    points: List[SpectrumPoint] = []
    for mode in modes:
        intensity = mode.raman_activity if key == "raman" else mode.ir_intensity
        if intensity is None:
            continue
        points.append(SpectrumPoint(x=float(mode.frequency_cm1) * factor, y=float(intensity), source_index=mode.index))
    return points


def broaden_frequency_spectrum(
    modes: Sequence[FrequencyMode],
    kind: str = "ir",
    fwhm_cm1: float = 12.0,
    step_cm1: float = 2.0,
    x_min: Optional[float] = None,
    x_max: Optional[float] = None,
    scale_factor: float | None = None,
) -> List[SpectrumPoint]:
    sticks = frequency_stick_spectrum(modes, kind, scale_factor=scale_factor)
    return gaussian_broadened_curve(sticks, fwhm=fwhm_cm1, step=step_cm1, x_min=x_min, x_max=x_max)


def gaussian_broadened_curve(
    sticks: Sequence[SpectrumPoint],
    fwhm: float,
    step: float,
    x_min: Optional[float] = None,
    x_max: Optional[float] = None,
) -> List[SpectrumPoint]:
    valid = [s for s in sticks if math.isfinite(s.x) and math.isfinite(s.y)]
    if not valid:
        return []
    fwhm = max(1e-6, float(fwhm))
    step = max(1e-6, float(step))
    sigma = fwhm / (2.0 * math.sqrt(2.0 * math.log(2.0)))
    lo = min(s.x for s in valid) - 4.0 * fwhm if x_min is None else float(x_min)
    hi = max(s.x for s in valid) + 4.0 * fwhm if x_max is None else float(x_max)
    n = max(1, int(math.floor((hi - lo) / step)) + 1)
    curve: List[SpectrumPoint] = []
    for i in range(n + 1):
        x = lo + i * step
        y = 0.0
        nearest_idx: Optional[int] = None
        nearest_dist = float("inf")
        for s in valid:
            dx = x - s.x
            contrib = s.y * math.exp(-0.5 * (dx / sigma) ** 2)
            y += contrib
            if abs(dx) < nearest_dist:
                nearest_dist = abs(dx)
                nearest_idx = s.source_index
        curve.append(SpectrumPoint(x=x, y=y, source_index=nearest_idx))
    return curve


def frequencies_table(modes: Sequence[FrequencyMode], scale_factor: float | None = None) -> TableData:
    factor = normalized_frequency_scale_factor(scale_factor)
    return TableData(
        title="Frequencies",
        columns=(
            TableColumn("index", "Mode"),
            TableColumn("frequency_cm1", "Frequency / cm^-1"),
            TableColumn("scale_factor", "Scale factor"),
            TableColumn("scaled_frequency_cm1", "Scaled frequency / cm^-1"),
            TableColumn("marker", "Marker"),
            TableColumn("ir_intensity", "IR intensity"),
            TableColumn("raman_activity", "Raman activity"),
            TableColumn("reduced_mass", "Reduced mass"),
            TableColumn("force_constant", "Force constant"),
        ),
        rows=tuple(frequency_table_rows(modes, factor)),
    )


def spectrum_csv(points: Sequence[SpectrumPoint], x_label: str = "x", y_label: str = "intensity") -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow([x_label, y_label, "source_index"])
    for p in points:
        writer.writerow([f"{p.x:.8f}", f"{p.y:.12g}", "" if p.source_index is None else p.source_index])
    return out.getvalue()


def table_csv(table: TableData) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow([c.title for c in table.columns])
    for row in table.rows:
        writer.writerow([row.get(c.key, "") for c in table.columns])
    return out.getvalue()


def frequency_spectrum_export_bundle(
    modes: Sequence[FrequencyMode],
    kind: str = "ir",
    *,
    scale_factor: float | None = None,
    fwhm_cm1: float = 12.0,
    step_cm1: float = 2.0,
) -> FrequencySpectrumExportBundle:
    """Return all CSV payloads for the 1.1.84 frequency/spectrum viewer."""

    factor = normalized_frequency_scale_factor(scale_factor)
    key = "raman" if kind.lower().startswith("raman") else "ir"
    table = frequencies_table(modes, scale_factor=factor)
    sticks = frequency_stick_spectrum(modes, key, scale_factor=factor)
    broadened = broaden_frequency_spectrum(modes, key, fwhm_cm1=fwhm_cm1, step_cm1=step_cm1, scale_factor=factor)
    y_label = "Raman activity" if key == "raman" else "IR intensity"
    return FrequencySpectrumExportBundle(
        kind=key,
        scale_factor=factor,
        table_csv=table_csv(table),
        sticks_csv=spectrum_csv(sticks, "Frequency / cm^-1", y_label),
        broadened_csv=spectrum_csv(broadened, "Frequency / cm^-1", y_label),
    )


def write_spectrum_png(
    path: str | Path,
    points: Sequence[SpectrumPoint],
    *,
    title: str = "Spectrum",
    width: int = 640,
    height: int = 420,
) -> Path:
    """Write a small dependency-free PNG preview for spectrum export tests.

    The GUI can still use Qt for screenshots, but this helper intentionally stays
    pure Python so export-path tests do not require an active display server.
    """

    out_path = Path(path)
    width = max(120, int(width))
    height = max(100, int(height))
    margin_l, margin_t, margin_r, margin_b = 52, 30, 22, 46
    pixels = bytearray([255] * (width * height * 3))

    def set_px(x: int, y: int, rgb: tuple[int, int, int]) -> None:
        if 0 <= x < width and 0 <= y < height:
            i = (y * width + x) * 3
            pixels[i:i + 3] = bytes(rgb)

    def line(x0: int, y0: int, x1: int, y1: int, rgb: tuple[int, int, int]) -> None:
        dx = abs(x1 - x0)
        sx = 1 if x0 < x1 else -1
        dy = -abs(y1 - y0)
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        while True:
            set_px(x0, y0, rgb)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    valid = [(float(p.x), float(p.y)) for p in points if math.isfinite(float(p.x)) and math.isfinite(float(p.y))]
    x0, y0, x1, y1 = margin_l, margin_t, width - margin_r, height - margin_b
    line(x0, y1, x1, y1, (0, 0, 0))
    line(x0, y0, x0, y1, (0, 0, 0))
    if valid:
        xs = [p[0] for p in valid]
        ys = [p[1] for p in valid]
        xmin, xmax = min(xs), max(xs)
        ymin, ymax = min(0.0, min(ys)), max(ys)
        if xmin == xmax:
            xmax = xmin + 1.0
        if ymin == ymax:
            ymax = ymin + 1.0
        def screen(x: float, y: float) -> tuple[int, int]:
            px = int(round(x0 + (x - xmin) / (xmax - xmin) * (x1 - x0)))
            py = int(round(y1 - (y - ymin) / (ymax - ymin) * (y1 - y0)))
            return px, py
        previous: tuple[int, int] | None = None
        for x, y in valid:
            px, py = screen(x, y)
            # Draw both a stem and a connected curve.  Stems make stick spectra
            # recognizable, while the connected line keeps broadened curves clear.
            line(px, y1, px, py, (80, 80, 80))
            if previous is not None:
                line(previous[0], previous[1], px, py, (0, 0, 0))
            previous = (px, py)
    data = b"".join(b"\x00" + bytes(pixels[row * width * 3:(row + 1) * width * 3]) for row in range(height))

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    if title:
        png += chunk(b"tEXt", b"Title\x00" + str(title).encode("utf-8", "replace"))
    png += chunk(b"IDAT", zlib.compress(data, 9))
    png += chunk(b"IEND", b"")
    out_path.write_bytes(png)
    return out_path


def _float_or_none(value: object) -> Optional[float]:
    try:
        return float(value)  # type: ignore[arg-type]
    except Exception:
        return None
