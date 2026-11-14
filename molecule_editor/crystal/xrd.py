from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from molecule_editor.core.models import Molecule
from molecule_editor.crystal.analysis import powder_xrd_peaks


@dataclass(frozen=True)
class PowderXrdOptions:
    wavelength: float = 1.5406
    two_theta_max: float = 60.0
    max_index: int = 8
    fwhm: float = 0.15
    step: float = 0.02

    def clipped(self) -> "PowderXrdOptions":
        return PowderXrdOptions(
            wavelength=float(np.clip(self.wavelength, 0.2, 5.0)),
            two_theta_max=float(np.clip(self.two_theta_max, 5.0, 170.0)),
            max_index=int(np.clip(int(self.max_index), 1, 20)),
            fwhm=float(np.clip(self.fwhm, 0.001, 5.0)),
            step=float(np.clip(self.step, 0.001, 1.0)),
        )


def compute_powder_xrd_pattern(mol: Molecule, options: PowderXrdOptions | None = None) -> dict[str, Any]:
    opts = (options or PowderXrdOptions()).clipped()
    peaks = powder_xrd_peaks(mol, wavelength=opts.wavelength, two_theta_max=opts.two_theta_max, max_index=opts.max_index)
    if not peaks:
        return {"options": opts, "peaks": [], "x": [], "y": []}
    x = np.arange(0.0, opts.two_theta_max + opts.step * 0.5, opts.step, dtype=np.float64)
    y = np.zeros_like(x)
    sigma = opts.fwhm / (2.0 * np.sqrt(2.0 * np.log(2.0)))
    for peak in peaks:
        center = float(peak["two_theta"])
        intensity = float(peak.get("relative_intensity", peak.get("intensity", 0.0)))
        y += intensity * np.exp(-0.5 * ((x - center) / max(sigma, 1.0e-9)) ** 2)
    ymax = float(y.max()) if len(y) else 0.0
    if ymax > 0:
        y = 100.0 * y / ymax
    return {"options": opts, "peaks": peaks, "x": x.tolist(), "y": y.tolist()}


def powder_xrd_pattern_csv(pattern: dict[str, Any]) -> str:
    lines = ["two_theta,intensity"]
    for x, y in zip(pattern.get("x") or [], pattern.get("y") or []):
        lines.append(f"{float(x):.6f},{float(y):.6f}")
    return "\n".join(lines) + "\n"


def powder_xrd_report_text(pattern: dict[str, Any], max_peaks: int = 300) -> str:
    opts = pattern.get("options")
    lines = ["Powder XRD simulation", "=" * 32]
    if isinstance(opts, PowderXrdOptions):
        lines.append(f"λ={opts.wavelength:.5g} Å, 2θmax={opts.two_theta_max:.1f}°, FWHM={opts.fwhm:.3f}°")
    lines.append("")
    lines.append(f"{'2θ / deg':>10}  {'d / Å':>10}  {'I/Imax':>8}  hkl")
    for peak in list(pattern.get("peaks") or [])[:max_peaks]:
        lines.append(f"{float(peak['two_theta']):10.3f}  {float(peak['d']):10.4f}  {float(peak.get('relative_intensity', 0.0)):8.1f}  {peak['hkl']}")
    if not pattern.get("peaks"):
        lines.append("No peaks calculated.")
    return "\n".join(lines)
