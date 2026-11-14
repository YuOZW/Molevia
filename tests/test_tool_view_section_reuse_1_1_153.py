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
        label = self._tool_label("builder-body")
        label.setObjectName("builder_body_label")
        section.addWidget(label)

    def _add_result_viewer_workflow_sections(self, mol, kind, item):  # noqa: ANN001
        self.result_build_calls = getattr(self, "result_build_calls", 0) + 1
        section = self._tool_section("Result", "test.result", expanded=True)
        label = self._tool_label("result-body")
        label.setObjectName("result_body_label")
        section.addWidget(label)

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


def _section(window, key: str):  # noqa: ANN001
    return window.findChild(QtWidgets.QWidget, f"toolSection_{key}")


def test_tool_view_restores_existing_section_when_schema_returns(dummy_window) -> None:
    dummy_window.molecules = [
        Molecule("builder", "", [], source_format="xyz"),
        Molecule("calc", "", [], source_format="gaussian_log", metadata={"job_type": "振動数計算"}),
    ]
    builder_item = _item(0)
    result_item = _item(1, "gaussian_job")

    dummy_window._update_tool_area(builder_item)
    first_builder_section = _section(dummy_window, "test.builder")
    assert first_builder_section is not None

    dummy_window._update_tool_area(result_item)
    assert _section(dummy_window, "test.result") is not None

    dummy_window._update_tool_area(builder_item)
    restored_builder_section = _section(dummy_window, "test.builder")

    assert restored_builder_section is first_builder_section
    assert dummy_window.builder_build_calls == 1
    assert dummy_window.result_build_calls == 1
    assert dummy_window.tool_sync_calls >= 1


def test_tool_view_persistent_pages_do_not_create_retired_top_level_windows(dummy_window) -> None:
    dummy_window.molecules = [
        Molecule("builder", "", [], source_format="xyz"),
        Molecule("calc", "", [], source_format="gaussian_log", metadata={"job_type": "振動数計算"}),
    ]
    dummy_window._update_tool_area(_item(0))
    dummy_window._update_tool_area(_item(1, "gaussian_job"))
    dummy_window._update_tool_area(_item(0))

    pages = getattr(dummy_window, "_tool_area_pages", {})
    assert len(pages) >= 2
    for page in pages.values():
        assert page.objectName() == "workflow_tools_container"
        assert "retired" not in str(page.objectName()).lower()
        assert page.window() is dummy_window.window()


def test_tool_view_existing_section_order_is_stable_after_restore(dummy_window) -> None:
    dummy_window.molecules = [
        Molecule("builder", "", [], source_format="xyz"),
        Molecule("calc", "", [], source_format="gaussian_log", metadata={"job_type": "振動数計算"}),
    ]
    builder_item = _item(0)
    result_item = _item(1, "gaussian_job")

    dummy_window._update_tool_area(builder_item)
    order_before = [
        dummy_window._tool_workflow_layout.itemAt(i).widget().objectName()
        for i in range(dummy_window._tool_workflow_layout.count())
        if dummy_window._tool_workflow_layout.itemAt(i).widget() is not None
    ]
    dummy_window._update_tool_area(result_item)
    dummy_window._update_tool_area(builder_item)
    order_after = [
        dummy_window._tool_workflow_layout.itemAt(i).widget().objectName()
        for i in range(dummy_window._tool_workflow_layout.count())
        if dummy_window._tool_workflow_layout.itemAt(i).widget() is not None
    ]

    assert order_after == order_before
