from __future__ import annotations

from dataclasses import dataclass

from molecule_editor.core.calculation_input import CalculationInput
from molecule_editor.gui.calculation_setup.model_adapter import (
    calculation_input_from_dialog,
    collect_dialog_state,
    profile_payload_from_state,
)
from molecule_editor.gui.calculation_setup.preview_panel import make_preview_document
from molecule_editor.gui.calculation_setup.profile_panel import summarize_profile
from molecule_editor.gui.calculation_setup.remote_panel_stub import default_remote_panel_state


class _Text:
    def __init__(self, value: str):
        self.value = value

    def text(self) -> str:
        return self.value


class _Combo:
    def __init__(self, value: str):
        self.value = value

    def currentText(self) -> str:
        return self.value


class _Plain:
    def __init__(self, value: str):
        self.value = value

    def toPlainText(self) -> str:
        return self.value


class _Dialog:
    program_combo = _Combo("Gaussian")
    job_combo = _Combo("構造最適化")
    work_dir_edit = _Text("/tmp/work")
    executable_edit = _Text("g16")
    profile_name_edit = _Text("default")
    input_text = _Plain("#p b3lyp/6-31g(d) opt\n")

    def _current_calculation_input(self) -> CalculationInput:
        return CalculationInput(title="adapter smoke")


def test_collect_dialog_state_and_profile_payload() -> None:
    state = collect_dialog_state(_Dialog())
    assert state.program == "Gaussian"
    assert state.job_label == "構造最適化"
    assert state.input_text.startswith("#p")
    payload = profile_payload_from_state(state)
    assert payload["profile_name"] == "default"
    assert "password" not in payload


def test_calculation_input_from_dialog_is_typed() -> None:
    model = calculation_input_from_dialog(_Dialog())
    assert isinstance(model, CalculationInput)
    assert model.title == "adapter smoke"


def test_preview_profile_and_remote_stub_helpers() -> None:
    preview = make_preview_document("Gaussian", "line1\nline2", language="gaussian")
    assert preview.first_lines(1) == "line1"
    profile = summarize_profile("/tmp/default.json", {"program": "Gaussian"})
    assert profile.display_name == "default"
    remote = default_remote_panel_state()
    assert remote.enabled is False
    assert remote.message == "リモートジョブ投入を行う前に実際のリモートプロファイルを読み込んでください。"
