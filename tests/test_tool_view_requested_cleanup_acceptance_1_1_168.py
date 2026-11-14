from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL_AREA = ROOT / "molecule_editor" / "gui" / "calculation_browser" / "tool_area.py"
def _tool_area_text() -> str:
    return TOOL_AREA.read_text(encoding="utf-8")


def test_requested_tool_view_cleanup_static_contract_holds() -> None:
    text = _tool_area_text()

    assert "Result viewer tools" not in text
    assert "結晶: よく使う" not in text
    assert "重ね合わせ: よく使う" not in text
    assert "計算結果: よく使う" not in text
    assert "return False" in text  # no saved state means collapsed by default
    assert "tool_section_expansion_scope" in text


from molecule_editor.core.models import Molecule


def _qt_modules():
    pytest.importorskip("PySide6")
    from PySide6 import QtCore, QtWidgets

    return QtCore, QtWidgets


def _app():
    _QtCore, QtWidgets = _qt_modules()
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app


class _DummyToolWindowMixin:
    def _sync_structure_scope_widget(self) -> None:
        pass

    def _sync_active_tool_area_controls(self) -> None:
        pass

    def _add_builder_workflow_sections(self, mol):  # noqa: ANN001
        section = self._tool_section("Geometry", "integration.geometry", expanded=True)
        section.addWidget(self._tool_label("body"))

    def _add_result_viewer_workflow_sections(self, mol, kind, item):  # noqa: ANN001
        section = self._tool_section("Gaussian Result", "integration.result", expanded=True)
        section.addWidget(self._tool_label("result"))

    def _is_overlay_molecule(self, mol) -> bool:  # noqa: ANN001
        return False


@pytest.fixture()
def dummy_window():
    _QtCore, QtWidgets = _qt_modules()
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


def _item(index: int, kind: str):
    QtCore, QtWidgets = _qt_modules()
    item = QtWidgets.QTreeWidgetItem([f"item {index}"])
    item.setData(0, QtCore.Qt.UserRole, index)
    from molecule_editor.gui.main_window_constants import TREE_KIND_ROLE

    item.setData(0, TREE_KIND_ROLE, kind)
    return item


def _section(window, key: str):  # noqa: ANN001
    _QtCore, QtWidgets = _qt_modules()
    return window.findChild(QtWidgets.QWidget, f"toolSection_{key}")


def _is_expanded(section) -> bool:  # noqa: ANN001
    _QtCore, QtWidgets = _qt_modules()
    return bool(section.findChild(QtWidgets.QToolButton).isChecked())


def test_requested_tool_view_collapse_and_same_kind_persistence_acceptance(dummy_window) -> None:
    _QtCore, QtWidgets = _qt_modules()
    dummy_window.molecules = [
        Molecule("step1", "", [], source_format="gaussian_log", metadata={"job_type": "構造最適化"}),
        Molecule("step2", "", [], source_format="gaussian_log", metadata={"job_type": "構造最適化"}),
        Molecule("builder", "", [], source_format="xyz"),
    ]

    dummy_window._update_tool_area(_item(0, "gaussian_step"))
    first = _section(dummy_window, "integration.result")
    assert first is not None
    assert not _is_expanded(first)

    first.findChild(QtWidgets.QToolButton).setChecked(True)
    _app().processEvents()

    dummy_window._update_tool_area(_item(1, "gaussian_step"))
    second = _section(dummy_window, "integration.result")
    assert second is not None
    assert _is_expanded(second)

    dummy_window._update_tool_area(_item(2, "molecule"))
    builder = _section(dummy_window, "integration.geometry")
    assert builder is not None
    assert not _is_expanded(builder)
