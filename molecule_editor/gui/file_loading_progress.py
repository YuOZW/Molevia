from __future__ import annotations

"""Status-bar progress helpers for structure file loading."""

from pathlib import Path

from PySide6 import QtWidgets

from molecule_editor.core.ux_responsiveness import ux_input_dropped, ux_input_first_feedback, ux_input_state_commit
from molecule_editor.gui.status_bar_utils import ensure_qstatus_bar


def can_start_file_loading(window, path_count: int) -> bool:
    """Guard every entry point, including drops that bypass the Open action."""
    if not path_count:
        ux_input_dropped(reason="no_file_paths", surface="file_open_load")
        return False
    if getattr(window, "_is_closing", False) or getattr(window, "_close_after_file_load", False):
        ux_input_dropped(reason="window_closing", surface="file_open_load")
        return False
    if getattr(window, "_file_loading_active", False) or window._file_loader.is_running():
        message = "現在のファイル読み込みが完了してから再度実行してください。"
        window.statusBar().showMessage(message, 5000)
        ux_input_first_feedback(surface="file_loader_busy_message", path_count=path_count)
        ux_input_dropped(reason="file_loader_busy", surface="file_open_load")
        QtWidgets.QMessageBox.information(window, "読み込み中", message)
        return False
    return True


def begin_file_loading_batch(window, total: int) -> None:
    """Initialize shared progress and cancellation state for a new batch."""
    window._file_loading_active = True
    window._file_loading_cancel_requested = False
    window._file_loader_loaded_any = False
    window._file_loading_total = max(0, int(total or 0))
    window._file_loading_completed = 0
    for name in ("open_action", "clear_open_files_action"):
        action = getattr(window, name, None)
        if action is not None:
            action.setEnabled(False)
    if isinstance(window, QtWidgets.QWidget):
        begin_file_loading_progress(window, window._file_loading_total)
        ensure_file_loading_cancel_button(window, window.cancel_file_loading)


def ensure_file_loading_progress_bar(window: QtWidgets.QWidget) -> QtWidgets.QProgressBar:
    """Return the reusable status-bar progress widget for file loading."""

    progress = getattr(window, "_file_loading_progress_bar", None)
    if progress is None:
        progress = QtWidgets.QProgressBar(window)
        progress.setObjectName("fileLoadingProgressBar")
        progress.setTextVisible(True)
        progress.setMinimumWidth(180)
        progress.setMaximumWidth(260)
        ensure_qstatus_bar(window).addPermanentWidget(progress)
        window._file_loading_progress_bar = progress  # type: ignore[attr-defined]
    progress.show()
    return progress


def begin_file_loading_progress(window: QtWidgets.QWidget, total: int = 0) -> None:
    """Show and reset the status-bar progress widget."""

    progress = ensure_file_loading_progress_bar(window)
    if total > 0:
        progress.setRange(0, total)
        progress.setValue(0)
        progress.setFormat(f"0/{total}")
    else:
        progress.setRange(0, 0)
        progress.setFormat("読み込み中")
    ensure_qstatus_bar(window).showMessage("ファイルを読み込み中...")


def update_file_loading_progress(window: QtWidgets.QWidget, completed: int, total: int, path: str = "") -> None:
    """Update the progress widget and status text for a loaded file."""

    progress = ensure_file_loading_progress_bar(window)
    if total > 0:
        value = min(max(0, completed), total)
        progress.setRange(0, total)
        progress.setValue(value)
        progress.setFormat(f"{value}/{total}")
    else:
        progress.setRange(0, 0)
        progress.setFormat("読み込み中")
    if path:
        ensure_qstatus_bar(window).showMessage(f"ファイルを読み込み中... {Path(path).name}")
    else:
        ensure_qstatus_bar(window).showMessage("ファイルを読み込み中...")


def update_file_loading_phase(window: QtWidgets.QWidget, current: int, total: int, path: str = "", phase: str = "") -> None:
    """Update the status-bar text for parser-internal progress without changing file count."""

    progress = ensure_file_loading_progress_bar(window)
    phase_text = str(phase or "parsing")
    if total > 0:
        value = min(max(0, int(current or 0)), int(total))
        progress.setRange(0, int(total))
        progress.setValue(value)
        progress.setFormat(f"{phase_text}: {value}/{int(total)}")
    else:
        progress.setRange(0, 0)
        progress.setFormat(phase_text)
    name = Path(path).name if path else ""
    if name:
        ensure_qstatus_bar(window).showMessage(f"ファイルを読み込み中... {name} / {phase_text}")
    else:
        ensure_qstatus_bar(window).showMessage(f"ファイルを読み込み中... {phase_text}")



def show_file_open_loading_feedback(window: QtWidgets.QWidget, paths, *, asynchronous: bool, source: str = "user") -> None:  # noqa: ANN001
    """Show feedback before parsing or worker startup begins."""

    total = len(paths or [])
    window._on_file_loading_started(total)  # type: ignore[attr-defined]
    first_path = str(paths[0]) if paths else ""
    # Static/mixin harnesses exercise startup policy without being QWidget
    # instances.  _on_file_loading_started() deliberately supports those
    # harnesses, so do not force construction of a Qt progress widget here.
    if isinstance(window, QtWidgets.QWidget):
        update_file_loading_progress(window, 0, total, first_path)
    ux_input_first_feedback(
        surface="file_loading_progress",
        path_count=total,
        asynchronous=bool(asynchronous),
        source=source,
    )
    ux_input_state_commit(
        surface="file_loading_progress_visible",
        path_count=total,
        asynchronous=bool(asynchronous),
        source=source,
    )

def ensure_file_loading_cancel_button(window: QtWidgets.QWidget, callback) -> QtWidgets.QPushButton:  # noqa: ANN001
    """Return the reusable status-bar cancel button for file loading."""

    button = getattr(window, "_file_loading_cancel_button", None)
    if button is None:
        button = QtWidgets.QPushButton("中断", window)
        button.setObjectName("fileLoadingCancelButton")
        button.setToolTip("現在のファイル読み込みを中断し、読み込めた構造まで表示します。")
        button.clicked.connect(callback)
        ensure_qstatus_bar(window).addPermanentWidget(button)
        window._file_loading_cancel_button = button  # type: ignore[attr-defined]
        window.file_loading_cancel_button = button  # type: ignore[attr-defined]
    button.show()
    button.setEnabled(True)
    return button


def hide_file_loading_cancel_button(window: QtWidgets.QWidget) -> None:
    button = getattr(window, "_file_loading_cancel_button", None)
    if button is not None:
        button.hide()


def mark_file_loading_cancel_requested(window: QtWidgets.QWidget) -> None:
    window._file_loading_cancel_requested = True  # type: ignore[attr-defined]
    button = getattr(window, "_file_loading_cancel_button", None)
    if button is not None:
        button.setEnabled(False)


def hide_file_loading_progress(window: QtWidgets.QWidget) -> None:
    """Hide the status-bar progress widget without destroying it."""

    progress = getattr(window, "_file_loading_progress_bar", None)
    if progress is not None:
        progress.hide()
