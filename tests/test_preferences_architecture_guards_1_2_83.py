from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_preferences_gui_does_not_depend_on_legacy_app_settings_or_heavy_modules():
    texts = []
    for path in sorted((ROOT / "molecule_editor" / "gui" / "preferences").glob("*.py")):
        texts.append(path.read_text(encoding="utf-8"))
    text = "\n".join(texts)
    assert "config.app_settings" not in text
    assert "QFileDialog.getOpenFileName" not in text
    assert "QFileDialog.getSaveFileName" not in text
    assert "import vtk" not in text
    assert "import numpy" not in text
    assert "import scipy" not in text


def test_startup_uses_canonical_preferences_not_legacy_app_settings_loader():
    text = (ROOT / "molecule_editor" / "gui" / "main_window_startup.py").read_text(encoding="utf-8")
    assert "load_startup_preferences" in text
    assert "load_app_settings" not in text
    assert "GlobalRuntimeSettings.from_preferences" in text


def test_scoped_registry_declares_canonical_preference_paths():
    text = (ROOT / "molecule_editor" / "settings" / "definitions.py").read_text(encoding="utf-8")
    assert "persistent_path" in text
    from molecule_editor.settings.registry import DEFAULT_SETTINGS_REGISTRY
    expected = {
        "visual.display_mode": "visual.display_mode",
        "visual.atom_label_mode": "visual.atom_label_mode",
        "crystal_overlay.ellipsoid_probability": "crystal_display.adp_probability",
        "analysis.xrd_wavelength": "crystal_display.xrd_wavelength",
        "analysis.void_probe_radius": "crystal_display.void_probe_radius",
        "camera.projection_mode": "visual.camera_projection_mode",
    }
    for key, path in expected.items():
        assert DEFAULT_SETTINGS_REGISTRY.get(key).persistent_path == path


def test_old_flat_preferences_widget_is_not_reintroduced_in_main_window():
    text = (ROOT / "molecule_editor" / "gui" / "main_window_view_state.py").read_text(encoding="utf-8")
    assert "PreferencesDialog" in text
    assert "QFormLayout" not in text
    assert "add_vtk_prewarm_preferences_row" not in text
