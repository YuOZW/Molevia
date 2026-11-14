from __future__ import annotations

import json
from pathlib import Path

from molecule_editor.core.preferences import MoleviaPreferences
from molecule_editor.core.visual_presets import get_visual_preset

ROOT = Path(__file__).resolve().parents[1]


def test_fresh_preferences_match_gaussview_visual_preset() -> None:
    prefs = MoleviaPreferences().normalized()
    preset = get_visual_preset("gaussview")
    assert preset is not None
    assert prefs.visual.visual_preset == "gaussview"
    assert prefs.visual.display_mode == preset.display_mode
    assert prefs.visual.color_mode == preset.color_mode
    assert prefs.visual.style_mode == preset.style_mode
    assert prefs.visual.bond_order_display_mode == preset.bond_order_display_mode
    assert prefs.visual.atom_label_mode == preset.atom_label_mode
    assert prefs.visual.outline_emphasis_enabled is preset.outline_emphasis


def test_packaged_legacy_settings_explicitly_identify_gaussview_as_default() -> None:
    data = json.loads((ROOT / "molecule_editor" / "app_settings.json").read_text(encoding="utf-8"))
    assert data["default_visual_preset"] == "gaussview"
    assert data["default_display_mode"] == "Ball-and-stick"
    assert data["default_color_mode"] == "Default"
    assert data["default_style_mode"] == "Default"
    assert data["default_bond_order_display_mode"] == "Explicit"
    assert data["default_outline_emphasis_enabled"] is False


def test_user_preferences_never_write_into_packaged_defaults(monkeypatch, tmp_path: Path) -> None:
    import molecule_editor.config.app_settings as app_settings_module
    from molecule_editor.config.constants import DEFAULT_APP_SETTINGS_PATH, PACKAGED_APP_SETTINGS_PATH

    assert DEFAULT_APP_SETTINGS_PATH != PACKAGED_APP_SETTINGS_PATH
    target = tmp_path / "Molevia" / "app_settings.json"
    monkeypatch.setattr(app_settings_module, "DEFAULT_APP_SETTINGS_PATH", target)
    created = app_settings_module.ensure_user_settings_file()
    data = json.loads(created.read_text(encoding="utf-8"))
    assert data["default_visual_preset"] == "gaussview"
