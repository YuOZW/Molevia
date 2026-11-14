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
        first = self._tool_section("Requested expanded", "test.shared", expanded=True)
        first.addWidget(self._tool_label("body"))
        second = self._tool_section("Requested collapsed", "test.secondary", expanded=False)
        second.addWidget(self._tool_label("secondary"))

    def _add_result_viewer_workflow_sections(self, mol, kind, item):  # noqa: ANN001
        self.result_build_calls = getattr(self, "result_build_calls", 0) + 1
        section = self._tool_section("Result shared", "test.shared", expanded=True)
        section.addWidget(self._tool_label("result"))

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


def _sections(window) -> list[QtWidgets.QWidget]:  # noqa: ANN001
    return window.findChildren(QtWidgets.QWidget, QtCore.QRegularExpression("^toolSection_"))


def _section(window, key: str):  # noqa: ANN001
    return window.findChild(QtWidgets.QWidget, f"toolSection_{key}")


def _is_expanded(section: QtWidgets.QWidget) -> bool:
    return bool(section.findChild(QtWidgets.QToolButton).isChecked())


def test_tool_view_sections_are_collapsed_by_default_even_when_callers_request_expanded(dummy_window) -> None:
    dummy_window.molecules = [Molecule("builder", "", [], source_format="xyz")]

    dummy_window._update_tool_area(_item(0))

    sections = _sections(dummy_window)
    assert sections
    assert all(not _is_expanded(section) for section in sections)


def test_tool_view_section_state_persists_for_same_structure_kind_even_across_rebuild(dummy_window) -> None:
    dummy_window.molecules = [
        Molecule("step1", "", [], source_format="gaussian_log", metadata={"job_type": "構造最適化"}),
        Molecule("step2", "", [], source_format="gaussian_log", metadata={"job_type": "構造最適化", "frequencies": [1]}),
    ]
    first_item = _item(0, "gaussian_step")
    second_item = _item(1, "gaussian_step")

    dummy_window._update_tool_area(first_item)
    first_section = _section(dummy_window, "test.shared")
    assert first_section is not None
    assert not _is_expanded(first_section)

    first_section.findChild(QtWidgets.QToolButton).setChecked(True)
    _app().processEvents()

    first_build_signature = getattr(dummy_window, "_tool_area_active_build_signature")
    dummy_window._update_tool_area(second_item)
    second_section = _section(dummy_window, "test.shared")

    assert getattr(dummy_window, "_tool_area_active_build_signature") != first_build_signature
    assert second_section is not None
    assert _is_expanded(second_section)


def test_tool_view_section_state_is_separated_by_structure_kind(dummy_window) -> None:
    dummy_window.molecules = [
        Molecule("builder", "", [], source_format="xyz"),
        Molecule("calc", "", [], source_format="gaussian_log", metadata={"job_type": "構造最適化"}),
    ]

    dummy_window._update_tool_area(_item(0, "molecule"))
    builder_section = _section(dummy_window, "test.shared")
    assert builder_section is not None
    builder_section.findChild(QtWidgets.QToolButton).setChecked(True)
    _app().processEvents()

    dummy_window._update_tool_area(_item(1, "gaussian_step"))
    result_section = _section(dummy_window, "test.shared")

    assert result_section is not None
    assert not _is_expanded(result_section)


def test_tool_view_section_state_does_not_force_full_rebuild(dummy_window) -> None:
    dummy_window.molecules = [Molecule("builder", "", [], source_format="xyz")]
    item = _item(0, "molecule")

    dummy_window._update_tool_area(item)
    signature_before = getattr(dummy_window, "_tool_area_active_build_signature")
    build_calls_before = dummy_window.builder_build_calls
    section = _section(dummy_window, "test.shared")
    assert section is not None
    section.findChild(QtWidgets.QToolButton).setChecked(True)
    _app().processEvents()

    dummy_window._update_tool_area(item)

    assert getattr(dummy_window, "_tool_area_active_build_signature") == signature_before
    assert dummy_window.builder_build_calls == build_calls_before
