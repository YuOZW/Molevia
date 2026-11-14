from __future__ import annotations

from types import SimpleNamespace

import pytest

PySide6 = pytest.importorskip("PySide6")
from PySide6 import QtCore, QtWidgets

from molecule_editor.core.models import Molecule


def _app() -> QtWidgets.QApplication:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app  # type: ignore[return-value]


class _DummyToolWindowMixin:
    def _sync_structure_scope_widget(self) -> None:
        self.scope_sync_calls = getattr(self, "scope_sync_calls", 0) + 1

    def _sync_active_tool_area_controls(self) -> None:
        self.tool_sync_calls = getattr(self, "tool_sync_calls", 0) + 1

    def _add_builder_workflow_sections(self, mol):  # noqa: ANN001
        self.builder_build_calls = getattr(self, "builder_build_calls", 0) + 1
        section = self._tool_section("Builder", "test.builder", expanded=True)
        section.addWidget(self._tool_label(getattr(mol, "name", "none")))

    def _add_result_viewer_workflow_sections(self, mol, kind, item):  # noqa: ANN001
        self.result_build_calls = getattr(self, "result_build_calls", 0) + 1
        section = self._tool_section("Result", "test.result", expanded=True)
        section.addWidget(self._tool_label(str(getattr(mol, "metadata", {}).get("job_type", ""))))

    def _is_overlay_molecule(self, mol) -> bool:  # noqa: ANN001
        return False


@pytest.fixture()
def dummy_window():
    _app()
    from molecule_editor.gui.calculation_browser.tool_area import CalculationBrowserToolAreaMixin

    class DummyToolWindow(_DummyToolWindowMixin, CalculationBrowserToolAreaMixin, QtWidgets.QWidget):
        def __init__(self) -> None:
            super().__init__()
            self.tool_area_widget = QtWidgets.QWidget(self)
            self.tool_area_layout = QtWidgets.QVBoxLayout(self.tool_area_widget)
            self.tree = QtWidgets.QTreeWidget()
            self.molecules = []
            self.view = SimpleNamespace()

    window = DummyToolWindow()
    yield window
    window.deleteLater()


def _item(index: int, kind: str = "") -> QtWidgets.QTreeWidgetItem:
    item = QtWidgets.QTreeWidgetItem([f"item {index}"])
    item.setData(0, QtCore.Qt.UserRole, index)
    from molecule_editor.gui.main_window_constants import TREE_KIND_ROLE

    item.setData(0, TREE_KIND_ROLE, kind)
    return item


def test_tool_view_reuses_build_when_only_item_and_molecule_identity_change(dummy_window) -> None:
    dummy_window.molecules = [
        Molecule("water-1", "", [], source_format="xyz"),
        Molecule("water-2", "", [], source_format="xyz"),
    ]
    first = _item(0)
    second = _item(1)

    dummy_window._update_tool_area(first)
    dummy_window._update_tool_area(second)

    assert dummy_window.builder_build_calls == 1
    assert dummy_window.tool_sync_calls == 1
    assert dummy_window._tool_area_active_build_signature == dummy_window._tool_area_build_signature(
        second,
        dummy_window.molecules[1],
        dummy_window._tool_workflow_state,
        "",
    )


def test_tool_view_rebuilds_when_workflow_schema_changes(dummy_window) -> None:
    dummy_window.molecules = [
        Molecule("editable", "", [], source_format="xyz"),
        Molecule("calc", "", [], source_format="gaussian_log", metadata={"job_type": "振動数計算"}),
    ]

    dummy_window._update_tool_area(_item(0))
    dummy_window._update_tool_area(_item(1, "gaussian_job"))

    assert dummy_window.builder_build_calls == 1
    assert dummy_window.result_build_calls == 1


def test_tool_area_build_signature_ignores_identity_but_sync_signature_tracks_it(dummy_window) -> None:
    from molecule_editor.workflow import WorkflowState

    mol_a = Molecule("a", "", [], source_format="xyz")
    mol_b = Molecule("b", "", [], source_format="xyz")
    item_a = _item(0)
    item_b = _item(1)

    assert dummy_window._tool_area_build_signature(item_a, mol_a, WorkflowState.BUILDER, "") == dummy_window._tool_area_build_signature(item_b, mol_b, WorkflowState.BUILDER, "")
    assert dummy_window._tool_area_sync_signature(item_a, mol_a, WorkflowState.BUILDER, "") != dummy_window._tool_area_sync_signature(item_b, mol_b, WorkflowState.BUILDER, "")
