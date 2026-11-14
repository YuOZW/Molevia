from __future__ import annotations

from typing import Any, Mapping


def _safe_int(value: Any, default: int = 1) -> int:
    try:
        parsed = int(value)
    except Exception:
        return default
    return parsed if parsed > 0 else default


def _energy_suffix(energy: Any) -> str:
    if energy is None:
        return ""
    try:
        return f": E={float(energy):.10f}"
    except Exception:
        text = str(energy).strip()
        return f": E={text}" if text else ""


def gaussian_structure_short_title(metadata: Mapping[str, Any], *, fallback_index: int = 1) -> str:
    """Return a short stable title for a Gaussian structure.

    This title is intended for compact UI labels and for the second line of XYZ
    coordinate text.  It deliberately avoids route/title/summary text because
    those can be multiline and make the coordinate tab hard to read.
    """

    job_type = str(metadata.get("job_type") or "").strip()
    fallback = _safe_int(fallback_index, 1)
    step = _safe_int(
        metadata.get("optimization_step")
        or metadata.get("irc_step")
        or metadata.get("scan_step")
        or metadata.get("step_index"),
        fallback,
    )
    energy = metadata.get("latest_energy_hartree")

    if job_type == "IRC":
        label = f"IRC.{_safe_int(metadata.get('irc_step') or step, step)}"
    elif job_type == "Scan":
        label = f"Scan.{step}"
    elif job_type in {"構造最適化", "TD-DFT構造最適化"}:
        label = f"Opt.{step}"
    elif job_type == "振動数計算":
        label = "Freq"
    elif job_type == "TD-DFT":
        label = "TD"
    elif job_type == "エネルギー計算":
        label = "Energy"
    else:
        label = job_type or f"Gaussian.{step}"

    return f"{label}{_energy_suffix(energy)}"
