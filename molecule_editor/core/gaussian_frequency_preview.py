from __future__ import annotations

from typing import List, Sequence, Tuple


def _safe_float_token(token: str):  # noqa: ANN202
    try:
        return float(str(token).replace("D", "E").replace("d", "e"))
    except Exception:
        return None


def _frequency_column_float(lines: Sequence[str], start: int, end: int, label: str, column: int):  # noqa: ANN202
    for i in range(start, end):
        if label in lines[i] and "--" in lines[i]:
            values = [_safe_float_token(x) for x in lines[i].split("--", 1)[1].split()]
            values = [x for x in values if x is not None]
            if 0 <= column < len(values):
                return values[column]
    return None


def _frequency_summary(lines: Sequence[str], start: int, end: int, column: int) -> str:
    freq = _frequency_column_float(lines, start, end, "Frequencies", column)
    red_mass = _frequency_column_float(lines, start, end, "Red. masses", column)
    frc = _frequency_column_float(lines, start, end, "Frc consts", column)
    ir = _frequency_column_float(lines, start, end, "IR Inten", column)
    raman = _frequency_column_float(lines, start, end, "Raman Activ", column)
    parts = []
    if freq is not None:
        parts.append(f"Frequency: {float(freq):.4f} cm^-1")
    if red_mass is not None:
        parts.append(f"Reduced mass: {float(red_mass):.4f}")
    if frc is not None:
        parts.append(f"Force constant: {float(frc):.4f}")
    if ir is not None:
        parts.append(f"IR intensity: {float(ir):.4f}")
    if raman is not None:
        parts.append(f"Raman activity: {float(raman):.4f}")
    return "\n".join(parts)


def _parse_displacements(lines: Sequence[str], start: int, end: int, n_modes: int) -> List[List[Tuple[float, float, float]]]:
    modes: List[List[Tuple[float, float, float]]] = [[] for _ in range(n_modes)]
    header_index = -1
    for i in range(start, end):
        if "Atom  AN" in lines[i]:
            header_index = i
            break
    if header_index < 0:
        return modes
    j = header_index + 1
    while j < end:
        parts = lines[j].split()
        if len(parts) < 2 + 3 * n_modes or not parts[0].lstrip("-").isdigit():
            break
        for mode_idx in range(n_modes):
            base = 2 + 3 * mode_idx
            vals = [_safe_float_token(parts[base]), _safe_float_token(parts[base + 1]), _safe_float_token(parts[base + 2])]
            if all(v is not None for v in vals):
                modes[mode_idx].append((float(vals[0]), float(vals[1]), float(vals[2])))
        j += 1
    return modes


def _make_mode(index: int, frequency: float, lines: Sequence[str], block_start: int, block_end: int, column: int, displacements: Sequence[Sequence[Tuple[float, float, float]]]) -> dict:
    mode = {
        "index": int(index),
        "frequency": float(frequency),
        "summary": _frequency_summary(lines, block_start, block_end, column),
        "displacements": list(displacements[column]) if column < len(displacements) else [],
    }
    for key, label in (("ir_intensity", "IR Inten"), ("raman_activity", "Raman Activ"), ("reduced_mass", "Red. masses"), ("force_constant", "Frc consts")):
        value = _frequency_column_float(lines, block_start, block_end, label, column)
        if value is not None:
            mode[key] = float(value)
    return mode


def parse_frequency_preview(lines: Sequence[str], start: int, end: int, limit: int = 3) -> Tuple[List[dict], bool]:
    """Return the first Gaussian frequency modes and whether more modes exist."""

    try:
        max_modes = max(0, int(limit))
    except Exception:
        max_modes = 3
    if max_modes <= 0:
        return [], False

    modes: List[dict] = []
    i = start
    while i < end and len(modes) < max_modes:
        if "Frequencies --" not in lines[i]:
            i += 1
            continue
        block_end = end
        for j in range(i + 1, end):
            if "Frequencies --" in lines[j] or "Thermochemistry" in lines[j] or "Normal termination" in lines[j]:
                block_end = j
                break
        values = [_safe_float_token(x) for x in lines[i].split("--", 1)[1].split()]
        values = [x for x in values if x is not None]
        displacements = _parse_displacements(lines, i, block_end, len(values))
        remaining = max_modes - len(modes)
        for column, value in enumerate(values[:remaining]):
            modes.append(_make_mode(len(modes) + 1, float(value), lines, i, block_end, column, displacements))
        if len(values) > remaining:
            return modes, True
        i = max(block_end, i + 1)

    truncated = any("Frequencies --" in lines[j] for j in range(i, end)) if len(modes) >= max_modes else False
    return modes, truncated
