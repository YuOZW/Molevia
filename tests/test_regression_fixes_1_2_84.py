from __future__ import annotations

from pathlib import Path

import pytest

from molecule_editor.core.preferences import MoleviaPreferences
from molecule_editor.settings import DEFAULT_SETTINGS_REGISTRY, PersistentSettingsProfile

ROOT = Path(__file__).resolve().parents[1]


def test_about_handler_is_owned_by_view_state_and_uses_dedicated_dialog() -> None:
    text = (ROOT / "molecule_editor/gui/main_window_view_state.py").read_text(encoding="utf-8")
    assert "def show_about(self)" in text
    assert "AboutMoleviaDialog" in text
    assert "QMessageBox.about" not in text


def test_canonical_xrd_default_preserves_historical_cu_ka_value() -> None:
    prefs = MoleviaPreferences().normalized()
    assert prefs.crystal_display.xrd_wavelength == pytest.approx(1.5406)
    profile = PersistentSettingsProfile(prefs, DEFAULT_SETTINGS_REGISTRY)
    assert profile.get("analysis.xrd_wavelength") == pytest.approx(1.5406)


def test_file_actions_stays_below_stage11_guardrail_after_feedback_split() -> None:
    path = ROOT / "molecule_editor/gui/main_window_file_actions.py"
    assert len(path.read_text(encoding="utf-8").splitlines()) <= 650
    progress = (ROOT / "molecule_editor/gui/file_loading_progress.py").read_text(encoding="utf-8")
    assert "def show_file_open_loading_feedback" in progress


def test_readme_names_current_release() -> None:
    from molecule_editor.version import APP_DISPLAY_NAME

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert APP_DISPLAY_NAME in readme
