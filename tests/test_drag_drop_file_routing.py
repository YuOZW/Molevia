from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.qt_test_utils import make_qt_app


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app()


class _DropHarnessMixin:
    """Small test double for MainWindowInputEventsMixin without VTK."""

    def __init__(self) -> None:
        super().__init__()
        self._drop_event_widgets = set()
        self.opened_paths: list[list[str]] = []

    def open_paths(self, paths: list[str]) -> None:
        self.opened_paths.append(list(paths))


def _mime_for_path(path: Path):
    from PySide6 import QtCore

    mime = QtCore.QMimeData()
    mime.setUrls([QtCore.QUrl.fromLocalFile(str(path))])
    return mime


def _attach_mime(event, mime):
    # Keep the Python QMimeData wrapper alive.  Some PySide6/Windows builds
    # otherwise expose event.mimeData() as a plain QObject for synthetic events.
    event._molevia_mime_data = mime
    return event


def _drag_enter_event(path: Path):
    from PySide6 import QtCore, QtGui

    mime = _mime_for_path(path)
    return _attach_mime(
        QtGui.QDragEnterEvent(
            QtCore.QPoint(4, 4),
            QtCore.Qt.DropAction.CopyAction,
            mime,
            QtCore.Qt.MouseButton.LeftButton,
            QtCore.Qt.KeyboardModifier.NoModifier,
        ),
        mime,
    )


def _drag_move_event(path: Path):
    from PySide6 import QtCore, QtGui

    mime = _mime_for_path(path)
    return _attach_mime(
        QtGui.QDragMoveEvent(
            QtCore.QPoint(4, 4),
            QtCore.Qt.DropAction.CopyAction,
            mime,
            QtCore.Qt.MouseButton.LeftButton,
            QtCore.Qt.KeyboardModifier.NoModifier,
        ),
        mime,
    )


def _drop_event(path: Path):
    from PySide6 import QtCore, QtGui

    mime = _mime_for_path(path)
    return _attach_mime(
        QtGui.QDropEvent(
            QtCore.QPointF(4, 4),
            QtCore.Qt.DropAction.CopyAction,
            mime,
            QtCore.Qt.MouseButton.LeftButton,
            QtCore.Qt.KeyboardModifier.NoModifier,
        ),
        mime,
    )


def test_file_drag_drop_accepts_drag_move_and_drop(qt_app, tmp_path: Path) -> None:
    from PySide6 import QtWidgets
    from molecule_editor.gui.main_window_input_events import MainWindowInputEventsMixin

    class Harness(_DropHarnessMixin, MainWindowInputEventsMixin, QtWidgets.QWidget):
        pass

    harness = Harness()
    sample = tmp_path / "water.xyz"
    sample.write_text("3\nwater\nO 0 0 0\nH 0 0 1\nH 0 1 0\n", encoding="utf-8")

    drag_move = _drag_move_event(sample)
    assert harness._handle_file_drag_or_drop_event(drag_move) is True
    assert drag_move.isAccepted()

    drop = _drop_event(sample)
    assert harness._handle_file_drag_or_drop_event(drop) is True
    assert [[os.path.normpath(path) for path in paths] for paths in harness.opened_paths] == [
        [os.path.normpath(str(sample))]
    ]


def test_file_drag_filter_also_handles_children_of_drop_targets(qt_app, tmp_path: Path) -> None:
    from PySide6 import QtWidgets
    from molecule_editor.gui.main_window_input_events import MainWindowInputEventsMixin

    class Harness(_DropHarnessMixin, MainWindowInputEventsMixin, QtWidgets.QWidget):
        pass

    harness = Harness()
    target = QtWidgets.QWidget(harness)
    child = QtWidgets.QWidget(target)
    harness._drop_event_widgets = {target}

    sample = tmp_path / "methane.xyz"
    sample.write_text("1\nC\nC 0 0 0\n", encoding="utf-8")

    event = _drag_enter_event(sample)
    assert harness._is_drop_event_target(child) is True
    assert harness.eventFilter(child, event) is True
    assert event.isAccepted()


def _drop_event_with_mime(mime):
    from PySide6 import QtCore, QtGui

    return _attach_mime(
        QtGui.QDropEvent(
            QtCore.QPointF(4, 4),
            QtCore.Qt.DropAction.CopyAction,
            mime,
            QtCore.Qt.MouseButton.LeftButton,
            QtCore.Qt.KeyboardModifier.NoModifier,
        ),
        mime,
    )


def test_file_drop_accepts_windows_filenamew_mime_fallback(qt_app, tmp_path: Path) -> None:
    from PySide6 import QtCore, QtWidgets
    from molecule_editor.gui.main_window_input_events import MainWindowInputEventsMixin

    class Harness(_DropHarnessMixin, MainWindowInputEventsMixin, QtWidgets.QWidget):
        pass

    harness = Harness()
    sample = tmp_path / "ethane.xyz"
    sample.write_text("1\nC\nC 0 0 0\n", encoding="utf-8")
    mime = QtCore.QMimeData()
    mime.setData('application/x-qt-windows-mime;value="FileNameW"', (str(sample) + "\0").encode("utf-16-le"))

    event = _drop_event_with_mime(mime)
    assert harness._handle_file_drag_or_drop_event(event) is True
    assert [[os.path.normpath(path) for path in paths] for paths in harness.opened_paths] == [
        [os.path.normpath(str(sample))]
    ]


def test_file_drop_target_accepts_related_qwindow_after_show(qt_app) -> None:
    from PySide6 import QtWidgets
    from molecule_editor.gui.main_window_input_events import MainWindowInputEventsMixin

    class Harness(_DropHarnessMixin, MainWindowInputEventsMixin, QtWidgets.QWidget):
        pass

    harness = Harness()
    harness.show()
    qt_app.processEvents()
    harness._install_file_drop_support()
    handle = harness.windowHandle()
    try:
        assert handle is not None
        assert harness._is_drop_event_target(handle) is True
    finally:
        harness.close()
        qt_app.processEvents()


def test_install_drop_support_preserves_non_native_children(qt_app, monkeypatch, tmp_path) -> None:
    from PySide6 import QtWidgets
    from molecule_editor.gui import windows_file_drop
    from molecule_editor.gui.main_window_input_events import MainWindowInputEventsMixin

    class Harness(_DropHarnessMixin, MainWindowInputEventsMixin, QtWidgets.QWidget):
        pass

    harness = Harness()
    child = QtWidgets.QLabel("Drop here", harness)
    # Exercise Windows handle lookup even on headless runners.
    monkeypatch.setattr(windows_file_drop, "is_windows_shell_drop_available", lambda: True)
    try:
        assert child.windowHandle() is None
        harness._install_file_drop_support()
        assert child.windowHandle() is None
        assert harness.windowHandle() is None
        harness.show()
        qt_app.processEvents()
        harness._install_file_drop_support()
        assert windows_file_drop._hwnd_from_target(harness) == int(harness.winId()) != 0
        assert windows_file_drop._hwnd_from_target(harness.windowHandle()) == int(harness.winId())
        assert windows_file_drop._hwnd_from_target(child) is None
        assert child.windowHandle() is None
        assert child.acceptDrops()
        sample = tmp_path / "water.xyz"
        sample.write_text("1\nwater\nO 0 0 0\n", encoding="utf-8")
        enter = _drag_enter_event(sample)
        qt_app.sendEvent(child, enter)
        assert enter.isAccepted()
        event = _drop_event(sample)
        qt_app.sendEvent(child, event)
        assert event.isAccepted()
        assert harness.opened_paths == [[os.path.normpath(str(sample))]]
    finally:
        qt_app.removeEventFilter(harness)
        harness.close()
        qt_app.processEvents()
