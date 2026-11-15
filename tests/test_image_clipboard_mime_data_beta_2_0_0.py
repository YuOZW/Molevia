from __future__ import annotations

from PySide6 import QtGui, QtWidgets

from molecule_editor.gui.main_window_view_state import _image_clipboard_mime_data


def test_transparent_clipboard_mime_includes_png_with_alpha() -> None:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    image = QtGui.QImage(4, 4, QtGui.QImage.Format.Format_RGBA8888)
    image.fill(QtGui.QColor(180, 40, 20, 0))
    image.setPixelColor(1, 1, QtGui.QColor(30, 100, 220, 255))

    mime = _image_clipboard_mime_data(image)
    assert mime.hasImage()
    assert mime.hasFormat("image/png")
    decoded = QtGui.QImage.fromData(mime.data("image/png"), "PNG")
    assert not decoded.isNull()
    assert decoded.pixelColor(0, 0).alpha() == 0
    assert decoded.pixelColor(1, 1).alpha() == 255
    del app
