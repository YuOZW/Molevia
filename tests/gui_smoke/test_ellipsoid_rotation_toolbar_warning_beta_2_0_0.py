from __future__ import annotations

from pathlib import Path

from PySide6 import QtCore, QtTest, QtWidgets

from tests.qt_test_utils import make_qt_app

ROOT = Path(__file__).resolve().parents[2]
ARTIFACT_DIR = ROOT / "test_calculation_logs/gui_debug/beta_runs/20261115_ellipsoid_outline_rotation_toolbar_warning_01"


def test_ellipsoid_outline_returns_after_camera_interaction(monkeypatch) -> None:
    monkeypatch.delenv("MOLEVIA_OUTLINE_BACKEND", raising=False)
    app = make_qt_app(require_vtk=True)
    from molecule_editor.core.molecule_io import read_cif
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    view = VTKMoleculeView()
    view.resize(720, 560)
    view.show()
    try:
        QtTest.QTest.qWait(120)
        view.set_molecule(read_cif(str(ROOT / "tests/fixtures/crystal/disorder_adp.cif")))
        view.set_outline_emphasis_enabled(True)
        QtTest.QTest.qWait(120)
        view.set_crystal_ellipsoid_visible(True)
        QtTest.QTest.qWait(120)

        camera = view.renderer.GetActiveCamera()
        camera.ParallelProjectionOn()
        camera.SetFocalPoint(0.35, 0.0, 0.0)
        camera.SetPosition(0.35, 0.0, 10.0)
        camera.SetViewUp(0.0, 1.0, 0.0)
        camera.SetParallelScale(1.2)
        view.renderer.ResetCameraClippingRange()
        view._render()
        QtTest.QTest.qWait(100)
        ellipsoid_outline = view.crystal_ellipsoid_outline_actor
        assert ellipsoid_outline is not None and ellipsoid_outline.GetVisibility()
        assert view.atom_outline_actor is None
        assert view.atom_actor.GetShaderProperty().GetNumberOfShaderReplacements() > 0
        assert not view.atom_actor.GetVisibility()
        ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
        view.capture_qimage(transparent=False, scale=1).save(str(ARTIFACT_DIR / "01_before_camera_rotation.png"))

        position_before = tuple(camera.GetPosition())
        widget = view.vtk_widget
        start = widget.rect().center()
        end = start + QtCore.QPoint(58, 36)
        QtTest.QTest.mousePress(widget, QtCore.Qt.MouseButton.RightButton, pos=start)
        QtTest.QTest.qWait(40)
        QtTest.QTest.mouseMove(widget, end, delay=40)
        QtTest.QTest.qWait(40)
        QtTest.QTest.mouseRelease(widget, QtCore.Qt.MouseButton.RightButton, pos=end)
        QtTest.QTest.qWait(450)

        assert tuple(camera.GetPosition()) != position_before
        assert ellipsoid_outline.GetVisibility()
        assert view.atom_outline_actor is None
        assert not view.atom_actor.GetVisibility()
        assert view.capture_qimage(transparent=False, scale=1).width() > 0
        view.capture_qimage(transparent=False, scale=1).save(str(ARTIFACT_DIR / "02_after_camera_rotation.png"))
    finally:
        view.close()
        QtTest.QTest.qWait(40)
        del app


def test_main_toolbar_has_stable_name_and_save_restore_emits_no_toolbar_warning() -> None:
    app = make_qt_app(require_vtk=True)
    from molecule_editor.gui.main_window import MainWindow

    messages: list[str] = []

    def capture_message(_kind, _context, message) -> None:  # noqa: ANN001
        messages.append(str(message))

    previous_handler = QtCore.qInstallMessageHandler(capture_message)
    window = None
    try:
        window = MainWindow()
        toolbars = window.findChildren(QtWidgets.QToolBar)
        main_toolbar = next(toolbar for toolbar in toolbars if toolbar.windowTitle() == "メイン")
        assert main_toolbar.objectName() == "mainToolBar"

        main_toolbar.setObjectName("")
        window.saveState()
        assert any("objectName' not set for QToolBar" in message for message in messages)
        messages.clear()
        main_toolbar.setObjectName("mainToolBar")
        state = window.saveState()
        assert not state.isEmpty()
        assert window.restoreState(state)
        window.close()
        app.processEvents()
        window = None
        assert not any("QMainWindow::saveState()" in message for message in messages)
    finally:
        if window is not None:
            window.close()
        QtCore.qInstallMessageHandler(previous_handler)
        app.processEvents()
        del app
