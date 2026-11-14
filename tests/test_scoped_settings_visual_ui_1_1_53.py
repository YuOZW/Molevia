from __future__ import annotations

import pytest

from tests.qt_test_utils import make_qt_app

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.settings import SettingScope, StructureSettingsProfile


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _molecule() -> Molecule:
    return Molecule(
        "water",
        "",
        [Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 1.0)],
        source_format="xyz",
        metadata={},
    )


def _set_combo_data(combo, value: str) -> None:  # noqa: ANN001
    idx = combo.findData(value)
    assert idx >= 0
    combo.setCurrentIndex(idx)


def test_global_visual_action_edits_runtime_when_structure_override_is_off(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _molecule()
        win._add_molecule(mol, activate=True)
        assert win.tool_area_widget.findChild(type(win.structure_scope_override_box), "visual_scope_override_box") is None
        assert not win.structure_scope_override_box.isChecked()

        win._set_color_mode("Monochrome")

        assert win.runtime_settings.get("visual.color_mode") == "Monochrome"
        assert "structure_settings" not in mol.metadata
        assert win.view.color_mode == "Monochrome"
    finally:
        win.close()


def test_left_scope_checkbox_enables_structure_visual_override(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _molecule()
        win._add_molecule(mol, activate=True)
        win.runtime_settings.set("visual.color_mode", "Default", win.settings_registry)

        win.structure_scope_override_box.setChecked(True)
        win.settings_writer.write("visual.color_mode", "Monochrome", target="structure", molecule=mol)
        win._apply_visual_settings_for_molecule(mol)

        profile = StructureSettingsProfile(mol, win.settings_registry)
        assert profile.get_section_scope("visual") is SettingScope.STRUCTURE
        assert mol.metadata["structure_settings"]["visual.color_mode"] == "Monochrome"
        assert win.runtime_settings.get("visual.color_mode") == "Default"
        assert win.view.color_mode == "Monochrome"
    finally:
        win.close()


def test_menu_runtime_change_does_not_override_structure_visual_settings(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _molecule()
        win._add_molecule(mol, activate=True)
        win.settings_writer.enable_structure_override_from_runtime(mol, "visual", preserve_existing=False)
        win.settings_writer.write("visual.color_mode", "Monochrome", target="structure", molecule=mol)
        win._apply_visual_settings_for_molecule(mol)
        assert win.view.color_mode == "Monochrome"

        win._set_color_mode("Default")

        assert win.runtime_settings.get("visual.color_mode") == "Default"
        assert mol.metadata["structure_settings"]["visual.color_mode"] == "Monochrome"
        assert win.view.color_mode == "Monochrome"
    finally:
        win.close()
