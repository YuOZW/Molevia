from __future__ import annotations

import csv
import io
from typing import Iterable, List, Optional, Sequence

from molecule_editor.core.models import Molecule
from molecule_editor.core.gaussian.models import ConvergenceMetric, EnergyPoint

_OPT_METRIC_KEYS = ("Maximum Force", "RMS Force", "Maximum Displacement", "RMS Displacement")


def energy_profile_from_molecules(molecules: Sequence[Molecule]) -> List[EnergyPoint]:
    """Return a Chemcraft-like energy profile from Gaussian frame molecules.

    The function is intentionally metadata-driven so the existing Gaussian log
    parser remains the compatibility source of truth.  It accepts any iterable
    of Molecule objects and silently skips frames without usable energies.
    """
    points: List[EnergyPoint] = []
    for frame_index, mol in enumerate(molecules, start=1):
        md = mol.metadata or {}
        energy = md.get("latest_energy_hartree")
        if energy is None:
            continue
        raw_step = md.get("irc_step") or md.get("optimization_step") or frame_index
        try:
            step = float(raw_step)
            e = float(energy)
        except Exception:
            continue
        job_type = str(md.get("job_type") or "")
        prefix = "IRC" if job_type == "IRC" else "Scan" if job_type == "Scan" else "Opt"
        label = f"{prefix}.{int(step) if step.is_integer() else step:g}"
        points.append(
            EnergyPoint(
                step=step,
                energy_hartree=e,
                label=label,
                job_index=_safe_int(md.get("job_index")),
                frame_index=frame_index,
                molecule=mol,
            )
        )
    return points


def convergence_metrics_from_molecules(molecules: Sequence[Molecule]) -> List[ConvergenceMetric]:
    rows: List[ConvergenceMetric] = []
    for frame_index, mol in enumerate(molecules, start=1):
        md = mol.metadata or {}
        step = _safe_int(md.get("optimization_step") or md.get("irc_step") or frame_index) or frame_index
        for item in md.get("optimization_thresholds") or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            try:
                value = float(item.get("value"))
            except Exception:
                continue
            threshold: Optional[float]
            try:
                threshold = float(item.get("threshold"))
            except Exception:
                threshold = None
            ok_raw = item.get("ok")
            ok = bool(ok_raw) if ok_raw is not None else None
            rows.append(ConvergenceMetric(step=step, name=name, value=value, threshold=threshold, ok=ok))
    return rows


def energy_profile_csv(points: Sequence[EnergyPoint]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["step", "energy_hartree", "relative_kcal_mol", "label", "job_index", "frame_index"])
    e0 = min((p.energy_hartree for p in points), default=0.0)
    for p in points:
        writer.writerow([
            f"{p.step:g}",
            f"{p.energy_hartree:.12f}",
            f"{(p.energy_hartree - e0) * 627.509474:.6f}",
            p.label,
            "" if p.job_index is None else p.job_index,
            "" if p.frame_index is None else p.frame_index,
        ])
    return out.getvalue()


def convergence_csv(metrics: Sequence[ConvergenceMetric]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["step", "metric", "value", "threshold", "ok"])
    for m in metrics:
        writer.writerow([
            m.step,
            m.name,
            f"{m.value:.12g}",
            "" if m.threshold is None else f"{m.threshold:.12g}",
            "" if m.ok is None else ("yes" if m.ok else "no"),
        ])
    return out.getvalue()


def profile_points_for_plot(points: Sequence[EnergyPoint]) -> List[tuple[float, float]]:
    return [(float(p.step), float(p.energy_hartree)) for p in points]


def _safe_int(value: object) -> Optional[int]:
    try:
        return int(value)  # type: ignore[arg-type]
    except Exception:
        return None
