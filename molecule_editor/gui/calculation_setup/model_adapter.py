from __future__ import annotations

"""Small adapter helpers for the compatibility calculation setup dialog.

Stage 11 keeps :class:`CalculationSetupDialog` as the public GUI entry point but
moves reusable state-extraction helpers into this module so future program tabs,
remote-job panels, and dashboard wiring do not need to grow the dialog file.
The helpers intentionally operate on duck-typed dialog-like objects to keep them
simple to unit-test without showing a Qt window.
"""

from dataclasses import dataclass
from typing import Any, Mapping

from molecule_editor.core.calculation_input import CalculationInput


@dataclass(frozen=True)
class CalculationSetupState:
    program: str
    job_label: str
    work_dir: str
    executable: str
    input_text: str
    profile_name: str = ""
    remote_profile_name: str = ""


def _text_value(obj: Any) -> str:
    if obj is None:
        return ""
    if hasattr(obj, "currentText"):
        return str(obj.currentText())
    if hasattr(obj, "text"):
        return str(obj.text())
    if hasattr(obj, "toPlainText"):
        return str(obj.toPlainText())
    return str(obj)


def collect_dialog_state(dialog: Any) -> CalculationSetupState:
    """Extract the stable, non-secret state needed by preview/profile panels."""

    return CalculationSetupState(
        program=_text_value(getattr(dialog, "program_combo", None)),
        job_label=_text_value(getattr(dialog, "job_combo", None)),
        work_dir=_text_value(getattr(dialog, "work_dir_edit", None)),
        executable=_text_value(getattr(dialog, "executable_edit", None)),
        input_text=_text_value(getattr(dialog, "input_text", None)),
        profile_name=_text_value(getattr(dialog, "profile_name_edit", None)),
        remote_profile_name=_text_value(getattr(dialog, "remote_profile_combo", None)),
    )


def calculation_input_from_dialog(dialog: Any) -> CalculationInput:
    """Return the core calculation model from a compatible dialog object."""

    builder = getattr(dialog, "_current_calculation_input", None)
    if not callable(builder):
        raise TypeError("dialog does not expose _current_calculation_input()")
    value = builder()
    if not isinstance(value, CalculationInput):
        raise TypeError("_current_calculation_input() did not return CalculationInput")
    return value


def profile_payload_from_state(state: CalculationSetupState) -> Mapping[str, str]:
    """Create a minimal profile payload without remote credentials."""

    return {
        "program": state.program,
        "job_label": state.job_label,
        "work_dir": state.work_dir,
        "executable": state.executable,
        "profile_name": state.profile_name,
        "remote_profile_name": state.remote_profile_name,
    }
