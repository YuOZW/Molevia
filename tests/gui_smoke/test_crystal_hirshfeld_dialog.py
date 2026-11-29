from types import SimpleNamespace

from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from molecule_editor.gui.crystal_hirshfeld import (
    FingerprintWidget, draw_fingerprint, select_hirshfeld_triangle, show_hirshfeld_dialog,
)
from tests.qt_test_utils import make_qt_app


class _View(QtCore.QObject):
    selection_changed = QtCore.Signal()


def _layer():
    return {
        "id": "surface", "name": "Reference surface",
        "hirshfeld": {
            "status": "verified", "diagnostics": [], "manifest": {},
            "fingerprint": {
                "di_edges": [0, 1, 2], "de_edges": [0, 1, 2], "area": [[1, 0], [0, 3]],
                "pairs": [{"inside": "O", "outside": "H", "area": 1, "percent": 25},
                          {"inside": "H", "outside": "O", "area": 3, "percent": 75}],
                "total_area": 4, "unclassified_area": 0, "outside_bins_area": 0,
            },
            "triangle_properties": {"areas": [1, 3], "bin_indices": [[0, 0], [1, 1]], "pairs": [["O", "H"], ["H", "O"]]},
            "selection": {"triangles": [], "bins": [], "pair": None},
        },
    }


def test_fingerprint_qtest_bin_and_pair_selection_and_surface_callback():
    app = make_qt_app()
    layer = _layer()
    window = QtWidgets.QMainWindow()
    window.view = _View(window)
    window.view.molecule = SimpleNamespace(metadata={"crystal_external_fields": [layer]}, modified=False)
    calls = []
    window.view._crystal_hirshfeld_selection_changed = lambda layer_id, selection: calls.append((layer_id, selection))
    try:
        window.show()
        dialog = show_hirshfeld_dialog(window)
        app.processEvents()
        point = dialog.plot.bin_rect(0, 0).center().toPoint()
        QtTest.QTest.mouseClick(dialog.plot, QtCore.Qt.LeftButton, pos=point)
        assert layer["hirshfeld"]["selection"] == {"triangles": [0], "bins": [[0, 0]], "pair": None}
        assert layer["revision"] == 1 and window.view.molecule.modified
        assert "25%" in dialog.summary.text()
        item = dialog.pairs.item(1, 0)
        QtTest.QTest.mouseClick(dialog.pairs.viewport(), QtCore.Qt.LeftButton,
                               pos=dialog.pairs.visualItemRect(item).center())
        assert layer["hirshfeld"]["selection"] == {"triangles": [1], "bins": [[1, 1]], "pair": ["H", "O"]}
        assert len(calls) == 2
        QtTest.QTest.mouseClick(dialog.pick_surface, QtCore.Qt.LeftButton)
        assert window.view._crystal_hirshfeld_pick_callback is not None
        window.view._crystal_hirshfeld_pick_callback("surface", 0)
        assert layer["hirshfeld"]["selection"]["triangles"] == [0]
        assert not dialog.pairs.selectedItems()
        clear = dialog.findChild(QtWidgets.QPushButton, "hirshfeld_clear_selection")
        QtTest.QTest.mouseClick(clear, QtCore.Qt.LeftButton)
        assert layer["hirshfeld"]["selection"]["triangles"] == []
        QtTest.QTest.mouseClick(dialog.pick_surface, QtCore.Qt.LeftButton)
        window.view.molecule = SimpleNamespace(metadata={})
        window.view.selection_changed.emit()
        assert window.view._crystal_hirshfeld_pick_callback is None
        assert not dialog.pick_surface.isChecked() and not dialog.pick_surface.isEnabled()
        assert dialog.pairs.rowCount() == 0
        dialog.close()
        assert window.view._crystal_hirshfeld_pick_callback is None
    finally:
        window.close()


def test_fingerprint_renderer_uses_saved_state_without_widget(tmp_path):
    make_qt_app()
    layer = _layer()
    image = QtGui.QImage(500, 500, QtGui.QImage.Format_RGBA8888)
    image.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(image)
    try:
        painter.setFont(QtGui.QFont("Arial", 10))
        draw_fingerprint(painter, image.rect(), layer)
    finally:
        painter.end()
    widget = FingerprintWidget(layer)
    widget.resize(500, 500)
    first = widget.bin_rect(0, 0).center().toPoint()
    empty = widget.bin_rect(0, 1).center().toPoint()
    assert image.pixelColor(first).alpha() == 255
    assert image.pixelColor(empty).alpha() == 0
    assert image.save(str(tmp_path / "fingerprint.png"), "PNG")
    assert layer["hirshfeld"]["selection"] == {"triangles": [], "bins": [], "pair": None}
    widget.close()


def test_unverified_surface_diagnostics_and_explicit_layer_choice(monkeypatch):
    make_qt_app()
    window = QtWidgets.QMainWindow()
    known = _layer()
    unverified = {"id": "unverified", "name": "Unverified surface", "hirshfeld": {
        "schema_version": 1, "status": "unverified", "manifest": {},
        "diagnostics": ["Density model source is missing."],
        "selection": {"triangles": [], "bins": [], "pair": None},
    }}
    window.view = _View(window)
    window.view.molecule = SimpleNamespace(metadata={"crystal_external_fields": [known, unverified]})
    monkeypatch.setattr(QtWidgets.QInputDialog, "getItem", lambda parent, title, label, names, **kw: (names[1], True))
    try:
        dialog = show_hirshfeld_dialog(window)
        assert dialog.layer_id == "unverified"
        assert "Density model source is missing." in dialog.summary.text()
        assert dialog.pairs.rowCount() == 0
        assert not dialog.pick_surface.isEnabled()
        assert not dialog.plot.isEnabled()
        assert window.view._crystal_hirshfeld_pick_callback is None
        dialog.close()
    finally:
        window.close()
