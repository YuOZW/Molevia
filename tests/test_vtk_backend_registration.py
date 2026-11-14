from __future__ import annotations

import os

import pytest


def test_vtk_backend_registration_produces_concrete_opengl_classes() -> None:
    pytest.importorskip("PySide6")
    pytest.importorskip("vtkmodules")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")

    from PySide6 import QtWidgets
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    view = VTKMoleculeView()
    try:
        render_window_class = view.render_window.GetClassName()
        renderer_class = view.renderer.GetClassName()

        assert render_window_class != "vtkRenderWindow"
        assert renderer_class != "vtkRenderer"
        assert any(token in render_window_class for token in ("OpenGL", "EGL", "OSOpenGL"))
        assert "OpenGL" in renderer_class
        app.processEvents()
    finally:
        view.close()


def test_molecule_view_registers_vtk_backend_before_qvtk_widget_construction() -> None:
    root = __import__("pathlib").Path(__file__).resolve().parents[1]
    text = (root / "molecule_editor" / "gui" / "molecule_view.py").read_text(encoding="utf-8")

    init_index = text.index("ensure_vtk_rendering_backend_registered()")
    load_index = text.index("load_vtk_view_classes()")
    widget_index = text.index("qvtk_widget_class(self)")
    assert init_index < load_index < widget_index
