from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

import os


def test_splash_pixmap_draws_packaged_icon_when_available(monkeypatch) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtGui, QtWidgets
    from molecule_editor.gui import splash_screen

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    assert app is not None
    called: dict[str, int] = {}

    def fake_icon_pixmap(size: int) -> QtGui.QPixmap:
        called["size"] = size
        pixmap = QtGui.QPixmap(size, size)
        pixmap.fill(QtGui.QColor(10, 120, 200))
        return pixmap

    monkeypatch.setattr(splash_screen, "_load_splash_icon_pixmap", fake_icon_pixmap)
    pixmap = splash_screen.build_splash_pixmap(width=320, height=220)

    assert not pixmap.isNull()
    assert called["size"] == 96


def test_about_dialog_includes_app_version(monkeypatch) -> None:
    from molecule_editor.gui import about_dialog
    from molecule_editor.gui.main_window_view_state import MainWindowViewStateMixin
    from molecule_editor.version import APP_VERSION_LABEL

    captured: dict[str, object] = {}

    class FakeAboutDialog:
        def __init__(self, parent, *, open_help_topic=None):  # noqa: ANN001
            captured["parent"] = parent
            captured["open_help_topic"] = open_help_topic
            captured["version"] = APP_VERSION_LABEL

        def exec(self) -> None:
            captured["exec"] = True

    monkeypatch.setattr(about_dialog, "AboutMoleviaDialog", FakeAboutDialog)
    owner = object()
    MainWindowViewStateMixin.show_about(owner)

    assert captured["parent"] is owner
    assert captured["version"] == APP_VERSION_LABEL
    assert captured["exec"] is True


def test_file_loading_progress_bar_lifecycle() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")
    from PySide6 import QtWidgets
    from molecule_editor.gui.main_window import MainWindow

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    win = MainWindow()
    try:
        win._on_file_loading_started(3)
        progress = win._file_loading_progress_bar
        assert progress is not None
        assert not progress.isHidden()
        assert progress.maximum() == 3
        assert progress.value() == 0
        assert not win.open_action.isEnabled()

        win._on_file_loading_progress(2, 3, "/tmp/example.xyz")
        assert progress.value() == 2
        assert progress.format() == "2/3"

        win._file_loader_loaded_any = True
        win._on_file_loading_finished()
        assert not progress.isVisible()
        assert win.open_action.isEnabled()
    finally:
        win.close()
        app.processEvents()
