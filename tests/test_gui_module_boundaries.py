from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUI = ROOT / "molecule_editor" / "gui"


def _line_count(relative: str) -> int:
    return len((ROOT / relative).read_text(encoding="utf-8").splitlines())


def test_stage11_main_window_was_split_into_dedicated_mixins() -> None:
    expected = [
        "main_window_input_events.py",
        "main_window_file_actions.py",
        "main_window_view_state.py",
    ]
    for filename in expected:
        assert (GUI / filename).exists(), filename

    main_text = (GUI / "main_window.py").read_text(encoding="utf-8")
    assert "MainWindowInputEventsMixin" in main_text
    assert "MainWindowFileActionsMixin" in main_text
    assert "MainWindowViewStateMixin" in main_text


def test_stage11_primary_gui_files_stay_below_refactor_guardrails() -> None:
    limits = {
        "molecule_editor/gui/main_window.py": 3000,
        "molecule_editor/gui/calculation_setup_dialog.py": 900,
        "molecule_editor/gui/main_window_calculation_browser.py": 900,
        "molecule_editor/gui/main_window_crystal_actions.py": 850,
        "molecule_editor/gui/main_window_file_actions.py": 650,
        "molecule_editor/gui/main_window_view_state.py": 850,
        "molecule_editor/gui/main_window_input_events.py": 300,
    }
    for relative, limit in limits.items():
        assert _line_count(relative) <= limit, f"{relative} is above the Stage 11 guardrail"


def test_calculation_setup_extension_points_exist() -> None:
    package = GUI / "calculation_setup"
    for filename in ["model_adapter.py", "preview_panel.py", "profile_panel.py", "remote_panel_stub.py", "execution_controller.py", "legacy_keywords.py"]:
        assert (package / filename).exists(), filename


def test_stage11_calculation_browser_and_crystal_splits_exist() -> None:
    assert (GUI / "calculation_browser" / "actions.py").exists()
    assert (GUI / "crystal" / "analysis_dialogs.py").exists()
    browser_text = (GUI / "main_window_calculation_browser.py").read_text(encoding="utf-8")
    crystal_text = (GUI / "main_window_crystal_actions.py").read_text(encoding="utf-8")
    assert "CalculationBrowserDialogActionsMixin" in browser_text
    assert "CrystalAnalysisDialogsMixin" in crystal_text
