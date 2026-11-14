from __future__ import annotations

import os
from typing import Any


class SafeQtApplication:
    """Thin QApplication proxy with a stable Python repr for pytest failures.

    Some PySide6/Qt/Python combinations can crash while pytest is formatting a
    failing traceback because pytest calls repr() on QApplication or QEvent
    objects.  Returning this proxy from Qt fixtures keeps normal test usage
    intact while making failure reporting deterministic.
    """

    def __init__(self, app: Any) -> None:
        self._app = app

    @property
    def app(self) -> Any:
        return self._app

    def __getattr__(self, name: str) -> Any:
        return getattr(self._app, name)

    def __repr__(self) -> str:
        return "<SafeQtApplication>"


def make_qt_app(*, require_vtk: bool = False, disable_vtk_render: bool = False) -> SafeQtApplication:
    import pytest

    pytest.importorskip("PySide6")
    if require_vtk:
        pytest.importorskip("vtkmodules")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if disable_vtk_render:
        os.environ.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")
    from PySide6 import QtWidgets

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    return SafeQtApplication(app)
