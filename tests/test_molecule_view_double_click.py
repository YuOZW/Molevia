from __future__ import annotations

import os

import pytest


def test_qt_double_click_dispatches_to_molecule_selection() -> None:
    pytest.importorskip("PySide6")
    pytest.importorskip("vtkmodules")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")

    from PySide6 import QtCore, QtGui, QtWidgets
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    view = VTKMoleculeView()
    try:
        view.resize(200, 100)
        view.vtk_widget.resize(200, 100)
        calls: list[tuple[str, int, int]] = []
        view._qt_to_vtk_display = lambda qx, qy: (int(qx), 99 - int(qy))  # type: ignore[method-assign]
        view._sync_vtk_interactor_event_position = lambda x, y: calls.append(("sync", int(x), int(y)))  # type: ignore[method-assign]
        view._on_double_click_position = lambda x, y: calls.append(("dbl", int(x), int(y)))  # type: ignore[method-assign]

        pos = QtCore.QPointF(10.0, 20.0)
        event = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseButtonDblClick,
            pos,
            pos,
            pos,
            QtCore.Qt.MouseButton.LeftButton,
            QtCore.Qt.MouseButton.LeftButton,
            QtCore.Qt.KeyboardModifier.NoModifier,
        )

        assert view.eventFilter(view.vtk_widget, event) is True
        assert calls == [("sync", 10, 79), ("dbl", 10, 79)]
        app.processEvents()
    finally:
        view.close()
