from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "molecule_editor" / "gui" / "molecule_view.py"


def test_molecule_canvas_disables_qt_context_menu_policy() -> None:
    source = SOURCE.read_text(encoding="utf-8")

    assert "self.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.NoContextMenu)" in source
    assert "self.vtk_widget.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.NoContextMenu)" in source


def test_molecule_canvas_swallows_context_menu_events_before_mouse_gestures() -> None:
    source = SOURCE.read_text(encoding="utf-8")

    context_index = source.index("isinstance(event, QtGui.QContextMenuEvent)")
    mouse_index = source.index("isinstance(event, QtGui.QMouseEvent)")
    assert context_index < mouse_index
    assert "event.accept()" in source[context_index:mouse_index]
    assert "return True" in source[context_index:mouse_index]
