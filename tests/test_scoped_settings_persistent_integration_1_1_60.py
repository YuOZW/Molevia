from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6 import QtWidgets

from tests.qt_test_utils import make_qt_app

from molecule_editor.config.app_settings import AppSettings
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.settings import (
    DEFAULT_SETTINGS_REGISTRY,
    GlobalRuntimeSettings,
    PersistentSettingsProfile,
    SettingScope,
    SettingsResolver,
    SettingsWriteTarget,
    SettingsWriter,
)


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _simple_molecule() -> Molecule:
    return Molecule(
        "water",
        "",
        [Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 1.0)],
        source_format="xyz",
        metadata={},
    )


def test_existing_app_settings_fields_have_registry_mappings() -> None:
    registry = DEFAULT_SETTINGS_REGISTRY

    assert registry.get("visual.display_mode").persistent_attr == "default_display_mode"
    assert registry.get("visual.color_mode").persistent_attr == "default_color_mode"
    assert registry.get("visual.style_mode").persistent_attr == "default_style_mode"
    assert registry.get("visual.bond_order_display_mode").persistent_attr == "default_bond_order_display_mode"
    assert registry.get("visual.outline_emphasis_enabled").persistent_attr == "default_outline_emphasis_enabled"
    assert registry.get("crystal.display_mode").persistent_attr == "crystal_default_packing_mode"
    assert registry.get("camera.projection_mode").persistent_attr == "default_camera_projection_mode"
    assert registry.get("camera.view_policy").persistent_attr == "view_camera_policy"

    profile = PersistentSettingsProfile(AppSettings(default_color_mode="Monochrome"), registry)
    assert profile.app_settings_key_map()["default_color_mode"] == "visual.color_mode"
    assert profile.has_persistent_storage("visual.color_mode") is True
    assert profile.has_persistent_storage("analysis.xrd_wavelength") is True


def test_persistent_writer_roundtrips_to_app_settings_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import molecule_editor.config.app_settings as app_settings_module

    settings_path = tmp_path / "app_settings.json"
    settings_path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(app_settings_module, "DEFAULT_APP_SETTINGS_PATH", settings_path)

    settings = AppSettings()
    runtime = GlobalRuntimeSettings.from_app_settings(settings)
    writer = SettingsWriter(settings, runtime)

    writer.write("visual.color_mode", "Monochrome", target=SettingsWriteTarget.PERSISTENT)
    writer.write("visual.style_mode", "Plastic", target=SettingsWriteTarget.PERSISTENT)
    writer.write("crystal.display_mode", "packing_2x2x2", target=SettingsWriteTarget.PERSISTENT)
    writer.write("camera.projection_mode", "Orthographic", target=SettingsWriteTarget.PERSISTENT)
    writer.write("camera.view_policy", "shared_zoom", target=SettingsWriteTarget.PERSISTENT, save_persistent=True)

    saved = json.loads(settings_path.read_text(encoding="utf-8"))
    assert saved["default_color_mode"] == "Monochrome"
    assert saved["default_style_mode"] == "Plastic"
    assert saved["crystal_default_packing_mode"] == "packing_2x2x2"
    assert saved["default_camera_projection_mode"] == "Orthographic"
    assert saved["view_camera_policy"] == "shared_zoom"

    loaded = app_settings_module.load_app_settings()
    profile = PersistentSettingsProfile(loaded)
    assert profile.get("visual.color_mode") == "Monochrome"
    assert profile.get("visual.style_mode") == "Plastic"
    assert profile.get("crystal.display_mode") == "packing_2x2x2"
    assert profile.get("camera.projection_mode") == "Orthographic"
    assert profile.get("camera.view_policy") == "shared_zoom"


def test_runtime_reset_uses_latest_persistent_profile_values() -> None:
    settings = AppSettings(default_color_mode="Default", default_style_mode="Flat")
    runtime = GlobalRuntimeSettings.from_app_settings(settings)
    writer = SettingsWriter(settings, runtime)

    runtime.set("visual.color_mode", "Monochrome")
    runtime.set("visual.style_mode", "Plastic")
    writer.write("visual.color_mode", "Default", target=SettingsWriteTarget.PERSISTENT)
    writer.write("visual.style_mode", "Matte", target=SettingsWriteTarget.PERSISTENT)

    writer.reset_section_to_persistent("visual", target=SettingsWriteTarget.RUNTIME)

    assert runtime.get("visual.color_mode") == "Default"
    assert runtime.get("visual.style_mode") == "Matte"


def test_missing_app_settings_fields_use_registry_defaults() -> None:
    settings = AppSettings.from_dict({"default_color_mode": "Monochrome"})
    profile = PersistentSettingsProfile(settings)

    assert profile.get("visual.color_mode") == "Monochrome"
    assert profile.get("analysis.xrd_wavelength") == pytest.approx(1.5406)
    assert profile.get("crystal_overlay.cell_visible") is True


def test_new_molecule_uses_runtime_profile_initialized_from_persistent_without_structure_settings(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        win.app_settings.default_color_mode = "Monochrome"
        win.app_settings.default_style_mode = "Plastic"
        win.runtime_settings = GlobalRuntimeSettings.from_app_settings(win.app_settings, win.settings_registry)
        win.settings_resolver = SettingsResolver(win.app_settings, win.runtime_settings, win.settings_registry)
        win.settings_writer = SettingsWriter(win.app_settings, win.runtime_settings, win.settings_registry)

        mol = _simple_molecule()
        win._add_molecule(mol, activate=True)

        assert win.settings_resolver.section_scope(mol, "visual") is SettingScope.RUNTIME
        assert win.settings_resolver.resolve("visual.color_mode", mol) == "Monochrome"
        assert win.settings_resolver.resolve("visual.style_mode", mol) == "Plastic"
        assert "structure_settings" not in mol.metadata
    finally:
        win.close()


def test_preferences_helper_writes_persistent_profile_and_non_scoped_app_settings(qt_app, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import molecule_editor.config.app_settings as app_settings_module
    from molecule_editor.gui.main_window import MainWindow

    settings_path = tmp_path / "app_settings.json"
    settings_path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(app_settings_module, "DEFAULT_APP_SETTINGS_PATH", settings_path)

    win = MainWindow()
    try:
        updated = win._save_preferences_values(
            {
                "visual.display_mode": "VDW",
                "visual.color_mode": "Monochrome",
                "visual.style_mode": "Glass",
                "visual.bond_order_display_mode": "Single",
                "visual.outline_emphasis_enabled": True,
                "crystal.display_mode": "asu_symmetry",
                "camera.projection_mode": "Orthographic",
                "camera.view_policy": "reset",
            },
            rotation_sensitivity=7.5,
            default_visual_preset="publication",
            high_quality_image_scale=5,
            builder_template_path="custom/templates.json",
        )

        assert updated["visual.color_mode"] == "Monochrome"
        assert PersistentSettingsProfile(win.app_settings).get("visual.color_mode") == "Monochrome"
        assert PersistentSettingsProfile(win.app_settings).get("crystal.display_mode") == "asu_symmetry"
        assert win.app_settings.rotation_sensitivity == pytest.approx(7.5)
        assert win.app_settings.default_visual_preset == "publication"
        assert win.app_settings.high_quality_image_scale == 5
        assert win.app_settings.builder_template_path == "custom/templates.json"

        saved = json.loads(settings_path.read_text(encoding="utf-8"))
        assert saved["default_display_mode"] == "VDW"
        assert saved["default_color_mode"] == "Monochrome"
        assert saved["default_style_mode"] == "Glass"
        assert saved["default_bond_order_display_mode"] == "Single"
        assert saved["default_outline_emphasis_enabled"] is True
        assert saved["crystal_default_packing_mode"] == "asu_symmetry"
        assert saved["default_camera_projection_mode"] == "Orthographic"
        assert saved["view_camera_policy"] == "reset"
        assert saved["rotation_sensitivity"] == pytest.approx(7.5)
    finally:
        win.close()
