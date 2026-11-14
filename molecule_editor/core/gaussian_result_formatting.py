from __future__ import annotations

"""Pure formatting helpers shared by the Gaussian log reader.

Keeping display-oriented formatting and file-level termination aggregation out of
``gaussian_log.py`` prevents the parser module from growing past the architecture
guardrail while keeping parsing behavior unchanged.
"""

from typing import Sequence


_TERMINATION_STATUS_LABELS = {
    "normal": "Normal termination",
    "error": "Error termination",
    "incomplete": "Incomplete",
}


def termination_status_label(status: object) -> str:
    key = str(status or "incomplete").strip().lower()
    return _TERMINATION_STATUS_LABELS.get(key, str(status or "Incomplete"))


def aggregate_termination_status(job_metas: Sequence[dict]) -> str:
    statuses = [str(job.get("termination_status") or "incomplete").lower() for job in job_metas]
    if any(status == "error" for status in statuses):
        return "error"
    if any(status == "incomplete" for status in statuses):
        return "incomplete"
    return "normal" if statuses else "incomplete"


def gaussian_messages_text(messages: Sequence[dict]) -> str:
    if not messages:
        return "警告/エラーは検出されませんでした。"
    out = ["Gaussian warnings / errors"]
    for msg in messages:
        severity = str(msg.get("severity") or "info").upper()
        line_no = int(msg.get("line_index", -1)) + 1
        out.append(f"[{severity}] line {line_no}: {msg.get('text', '')}")
    return "\n".join(out).rstrip()


def td_states_text(states: Sequence[dict]) -> str:
    if not states:
        return "TD-DFT励起状態は検出されませんでした。"
    out = ["TD-DFT excited states", "", f"{'State':>5s}  {'Energy/eV':>10s}  {'Wavelength/nm':>14s}  {'f':>9s}"]
    for state in states:
        try:
            out.append(
                f"{int(state.get('index', 0)):5d}  {float(state.get('energy_ev')):10.4f}  "
                f"{float(state.get('wavelength_nm')):14.2f}  {float(state.get('oscillator_strength')):9.4f}"
            )
        except Exception:
            out.append(str(state.get("line") or state))
    return "\n".join(out).rstrip()


def orbital_rank_label(index: int, homo_index: int) -> str:
    if homo_index <= 0:
        return f"MO {index}"
    if index == homo_index:
        return "HOMO"
    if index < homo_index:
        return f"HOMO-{homo_index - index}"
    if index == homo_index + 1:
        return "LUMO"
    return f"LUMO+{index - homo_index - 1}"


__all__ = [
    "aggregate_termination_status",
    "gaussian_messages_text",
    "orbital_rank_label",
    "td_states_text",
    "termination_status_label",
]
