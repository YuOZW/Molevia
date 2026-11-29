from __future__ import annotations

from pathlib import Path
import threading
import time

import pytest
from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from tests.qt_test_utils import make_qt_app


def _cube(path: Path):
    values = [str(i) for i in range(3) for _j in range(3) for _k in range(3)]
    path.write_text("external field test\ncoordinate field\n0 0 0 0\n-3 1 0 0\n-3 0 1 0\n-3 0 0 1\n"
                    + " ".join(values) + "\n", encoding="utf-8")
    return path


def _wait(predicate):
    app = QtWidgets.QApplication.instance()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        app.processEvents(QtCore.QEventLoop.AllEvents, 10)
        if predicate():
            return
        threading.Event().wait(.001)
    raise AssertionError("External-field UI did not settle")


def _finish_job(window):
    _wait(lambda: not window._crystal_external_field_jobs.controller.is_running())


def test_external_field_menu_import_metadata_and_update(tmp_path, monkeypatch):
    app = make_qt_app(require_vtk=True)
    from molecule_editor.gui.main_window import MainWindow
    from molecule_editor.gui.crystal import external_field_actions

    window = MainWindow()
    try:
        window.open_paths([str(Path("tests/fixtures/crystal/minimal.cif").resolve())], asynchronous=False)
        path = _cube(tmp_path / "field.cube")
        monkeypatch.setattr(external_field_actions, "get_open_file_name", lambda *a, **k: (str(path), ""))
        original = [atom.pos() for atom in window.view.molecule.atoms]
        camera = window.view.camera_state()

        def choose_metadata():
            dialog = app.activeModalWidget()
            for key, value in (("quantity", "electron_density"), ("scalar_unit", "e/angstrom^3")):
                field = dialog.findChild(QtWidgets.QComboBox, f"external_field_{key}")
                field.setCurrentIndex(field.findData(value))
            field = dialog.findChild(QtWidgets.QLineEdit, "external_field_name")
            field.selectAll()
            QtTest.QTest.keyClicks(field, "Known density")
            buttons = dialog.findChild(QtWidgets.QDialogButtonBox)
            buttons.button(QtWidgets.QDialogButtonBox.Ok).click()

        QtCore.QTimer.singleShot(0, choose_metadata)
        action = next(action for action in window.findChildren(QtGui.QAction) if action.text() == "外部格子場・等値面を開く...")
        action.trigger()
        _finish_job(window)
        [layer] = window.view.molecule.metadata["crystal_external_fields"]
        assert layer["name"] == "Known density"
        assert layer["quantity"] == "electron_density" and layer["scalar_unit"] == "e/angstrom^3"
        assert layer["surface"]["points"]
        window.update_crystal_external_field(layer["id"], {"isovalue": 1.5, "opacity": .25, "visible": False})
        _finish_job(window)
        [updated] = window.view.molecule.metadata["crystal_external_fields"]
        assert updated["display"]["isovalue"] == 1.5 and updated["display"]["opacity"] == .25
        assert not updated["display"]["visible"]
        assert [atom.pos() for atom in window.view.molecule.atoms] == original
        assert window.view.camera_state() == camera
    finally:
        window.close()


def test_external_target_mismatch_requires_registration_confirmation(tmp_path):
    app = make_qt_app(require_vtk=True)
    from molecule_editor.gui.main_window import MainWindow

    window = MainWindow()
    timer = QtCore.QTimer()
    timer.setInterval(5)
    decisions = []
    try:
        window.open_paths([str(Path("tests/fixtures/crystal/minimal.cif").resolve())], asynchronous=False)
        path = _cube(tmp_path / "mismatch.cube")

        def decline():
            dialog = app.activeModalWidget()
            if dialog is not None and dialog.windowTitle() == "外部場の構造対応を確認":
                decisions.append("cancel")
                dialog.reject()

        timer.timeout.connect(decline)
        timer.start()
        settings = {"quantity": "electron_density", "scalar_unit": "e/angstrom^3", "target_hash": "f" * 64}
        window.import_crystal_external_field(path, settings)
        _finish_job(window)
        assert decisions == ["cancel"] and not window.view.molecule.metadata.get("crystal_external_fields")
        timer.timeout.disconnect(decline)

        def accept():
            dialog = app.activeModalWidget()
            if dialog is not None and dialog.windowTitle() == "外部場の構造対応を確認":
                buttons = dialog.findChild(QtWidgets.QDialogButtonBox)
                apply = buttons.button(QtWidgets.QDialogButtonBox.Apply)
                assert not apply.isEnabled()
                reason = dialog.findChild(QtWidgets.QLineEdit, "external_field_registration_reason")
                QtTest.QTest.keyClicks(reason, "Synthetic registration verified")
                QtTest.QTest.mouseClick(apply, QtCore.Qt.LeftButton)
                decisions.append("apply")

        timer.timeout.connect(accept)
        window.import_crystal_external_field(path, settings)
        _finish_job(window)
        [layer] = window.view.molecule.metadata["crystal_external_fields"]
        assert decisions == ["cancel", "apply"]
        assert layer["provenance"]["registration_confirmation"]["reason"] == "Synthetic registration verified"
    finally:
        timer.stop()
        window.close()
