from __future__ import annotations

from pathlib import Path

import pytest
from PySide6 import QtWidgets

from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Atom, Molecule
from tests.qt_test_utils import make_qt_app

ROOT = Path(__file__).resolve().parents[1]
TOOL_AREA = ROOT / "molecule_editor" / "gui" / "calculation_browser" / "tool_area.py"


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _mol(
    name: str,
    *,
    path: str = "water.xyz",
    source_format: str = "xyz",
    metadata: dict | None = None,
) -> Molecule:
    return Molecule(
        name=name,
        path=path,
        atoms=[Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 0.96)],
        source_format=source_format,
        metadata=dict(metadata or {}),
    )


def _visible_tool_texts(win) -> list[str]:  # noqa: ANN001
    texts: list[str] = []
    widgets = list(win.tool_area_widget.findChildren(QtWidgets.QToolButton))
    widgets.extend(win.tool_area_widget.findChildren(QtWidgets.QLabel))
    for widget in widgets:
        try:
            if hasattr(widget, "text"):
                texts.append(str(widget.text()))
        except RuntimeError:
            continue
    return texts


def _marker(win, key: str):  # noqa: ANN001
    return win.tool_area_widget.findChild(QtWidgets.QWidget, f"toolSection_{key}")


def test_builder_and_crystal_workflow_titles_are_not_in_tool_area_source() -> None:
    text = TOOL_AREA.read_text(encoding="utf-8")
    assert "Builder tools" not in text
    assert "Crystal viewer tools" not in text
    assert "workflow.builder" in text
    assert "workflow.crystal_viewer" in text


def test_builder_workflow_keeps_hidden_identity_marker_without_visible_header(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        win._add_molecule(_mol("editable"), activate=True)
        qt_app.processEvents()

        marker = _marker(win, "workflow.builder")
        assert marker is not None
        assert marker.property("molevia_tool_section_marker") is True
        assert marker.isHidden()

        texts = _visible_tool_texts(win)
        assert "Builder tools" not in texts
        assert "構造編集" in texts
    finally:
        win.close()


def test_crystal_workflow_keeps_hidden_identity_marker_without_visible_header(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        crystal = annotate_document_kind(_mol("crystal", path="crystal.cif", source_format="cif"), DocumentKind.CRYSTAL)
        win._add_molecule(crystal, activate=True)
        qt_app.processEvents()

        marker = _marker(win, "workflow.crystal_viewer")
        assert marker is not None
        assert marker.property("molevia_tool_section_marker") is True
        assert marker.isHidden()

        texts = _visible_tool_texts(win)
        assert "Crystal viewer tools" not in texts
        assert "結晶表示設定" in texts
    finally:
        win.close()
