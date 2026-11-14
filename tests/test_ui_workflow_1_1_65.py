from __future__ import annotations

from PySide6 import QtCore, QtWidgets
import pytest

from tests.qt_test_utils import make_qt_app

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.documents import DocumentKind, annotate_document_kind, capabilities_for_molecule
from molecule_editor.settings import SettingScope, StructureSettingsProfile


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _plain_molecule(name: str = "water") -> Molecule:
    return Molecule(
        name,
        "",
        [Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 1.0)],
        source_format="xyz",
        metadata={},
    )


def test_scope_override_checkbox_is_between_tree_and_view_policy(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        assert win.left_vertical_splitter.indexOf(win.tree) == 0
        assert win.left_vertical_splitter.indexOf(win.structure_scope_widget) == 1
        assert win.left_vertical_splitter.indexOf(win.view_camera_policy_widget) == 2
        assert win.structure_scope_override_box.text() == "個別設定を有効"
    finally:
        win.close()


def test_tool_area_does_not_include_visual_settings_section(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _plain_molecule()
        win._add_molecule(mol, activate=True)
        assert win.tool_area_widget.findChild(type(win.structure_scope_override_box), "visual_scope_override_box") is None
        labels = [label.text() for label in win.tool_area_widget.findChildren(type(win.structure_scope_status_label))]
        assert "表示設定" not in "\n".join(labels)
        assert win.tool_area_widget.findChild(type(win.display_combo), "visual_display_mode_combo") is None
    finally:
        win.close()


def test_left_scope_checkbox_toggles_selected_structure_sections(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _plain_molecule()
        win._add_molecule(mol, activate=True)
        box = win.structure_scope_override_box
        assert box.isEnabled()
        assert not box.isChecked()

        box.setChecked(True)
        profile = StructureSettingsProfile(mol, win.settings_registry)
        assert profile.get_section_scope("visual") is SettingScope.STRUCTURE
        assert profile.get_section_scope("camera") is SettingScope.STRUCTURE

        box.setChecked(False)
        profile = StructureSettingsProfile(mol, win.settings_registry)
        assert profile.get_section_scope("visual") is not SettingScope.STRUCTURE
        assert profile.get_section_scope("camera") is not SettingScope.STRUCTURE
    finally:
        win.close()


def test_structure_editing_tab_removed_and_tools_only_for_editable_molecules(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        labels = [win.tabs.tabText(i) for i in range(win.tabs.count())]
        assert "構造編集" not in labels

        editable = _plain_molecule("editable")
        win._add_molecule(editable, activate=True)
        section_headers = [button.text() for button in win.tool_area_widget.findChildren(QtWidgets.QToolButton)]
        assert "構造編集" in section_headers

        readonly = annotate_document_kind(_plain_molecule("calc"), DocumentKind.CALCULATION)
        win._add_molecule(readonly, activate=True)
        qt_app.processEvents()
        section_headers = [button.text() for button in win.tool_area_widget.findChildren(QtWidgets.QToolButton)]
        assert "構造編集" not in section_headers
    finally:
        win.close()


def test_calculation_and_crystal_documents_are_always_locked() -> None:
    calc = annotate_document_kind(_plain_molecule("calc"), DocumentKind.CALCULATION)
    crystal = annotate_document_kind(_plain_molecule("crystal"), DocumentKind.CRYSTAL)

    assert calc.read_only is True
    assert crystal.read_only is True
    assert capabilities_for_molecule(calc).geometry_editable is False
    assert capabilities_for_molecule(crystal).geometry_editable is False


def test_tree_context_can_create_editable_copy_from_locked_structure(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        locked = annotate_document_kind(_plain_molecule("locked"), DocumentKind.CALCULATION)
        win._add_molecule(locked, activate=True)
        assert len(win.molecules) == 1

        copy = win.create_editable_copy_from_molecule(locked, activate=True)

        assert copy is not locked
        assert copy.read_only is False
        assert copy.source_format == "xyz"
        assert copy.metadata.get("editable_copy_of_document_kind") == DocumentKind.CALCULATION.value
        assert capabilities_for_molecule(copy).geometry_editable is True
        assert len(win.molecules) == 2
        assert win.view.molecule is copy
    finally:
        win.close()


def test_file_loading_cancel_button_requests_cancel_and_preserves_partial_state(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        first = _plain_molecule("first")
        win._add_molecule(first, activate=True)
        win._on_file_loading_started(3)
        assert not win.file_loading_cancel_button.isHidden()
        assert win._file_loading_cancel_requested is False

        win.file_loading_cancel_button.click()

        assert win._file_loading_cancel_requested is True
        assert len(win.molecules) == 1
        assert win.view.molecule is first
        win._on_file_loading_finished()
    finally:
        win.close()
