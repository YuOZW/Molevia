from __future__ import annotations

import sys

from molecule_editor.app_runtime import (
    create_application,
    force_stable_windows_qt_darkmode,
    install_qt_message_filter,
    sanitize_windows_platform_args,
)

force_stable_windows_qt_darkmode()
sanitize_windows_platform_args(sys.argv)

from PySide6 import QtCore, QtWidgets

from molecule_editor.app_gui_startup import queue_startup_open_paths, select_initial_workspace_tab
from molecule_editor.app_startup import collect_startup_open_request
from molecule_editor.config.logging_config import configure_logging, get_logger
from molecule_editor.gui.app_icon import apply_current_app_icon, configure_windows_app_id, install_app_icon_theme_sync
from molecule_editor.gui.error_reporter import install_exception_hook, record_ux_probe_started, show_exception_dialog
from molecule_editor.gui.splash_screen import (
    create_startup_splash,
    move_to_default_main_window_start_position,
    set_splash_message,
    should_show_startup_splash,
)
from molecule_editor.gui.wheel_guard import install_wheel_value_change_guard
from molecule_editor.gui.windows_taskbar import (
    configure_windows_taskbar_after_show,
    configure_windows_taskbar_before_show,
)
from molecule_editor.gui.theme import apply_light_application_palette
from molecule_editor.version import APP_NAME, APP_VERSION_LABEL

_LOG = get_logger(__name__)

# Keep this global for tests and for future embedders that monkeypatch the main
# window class, while avoiding the heavy GUI/VTK import before the splash exists.
MainWindow = None


def _force_stable_windows_qt_darkmode() -> None:
    """Compatibility wrapper for tests and external startup hooks."""

    force_stable_windows_qt_darkmode()


def _sanitize_windows_platform_args(argv: list[str]) -> None:
    """Compatibility wrapper for tests and external startup hooks."""

    sanitize_windows_platform_args(argv)


def _resolve_main_window_class():
    global MainWindow
    if MainWindow is None:
        from molecule_editor.gui.main_window import MainWindow as _MainWindow

        MainWindow = _MainWindow
    return MainWindow


def _install_qt_message_filter() -> None:
    """Compatibility wrapper around app_runtime.install_qt_message_filter()."""

    install_qt_message_filter()


def _create_application(argv: list[str]) -> QtWidgets.QApplication:
    """Compatibility wrapper used by tests and startup profiler."""

    return create_application(argv, QtWidgets.QApplication)


def main() -> int:
    log_path = configure_logging()
    _LOG.info("Starting %s; log file: %s", APP_VERSION_LABEL, log_path)
    configure_windows_app_id()
    _install_qt_message_filter()
    install_exception_hook()
    app = _create_application(sys.argv)
    apply_light_application_palette(app)
    record_ux_probe_started()
    app.setApplicationName(APP_NAME)
    if hasattr(app, "setApplicationVersion"):
        app.setApplicationVersion(APP_VERSION_LABEL)
    install_wheel_value_change_guard(app)
    apply_current_app_icon(app)
    install_app_icon_theme_sync(app)

    splash = None
    if should_show_startup_splash(app):
        splash = create_startup_splash()
        move_to_default_main_window_start_position(splash)
        splash.show()
        set_splash_message(splash, "Moleviaを起動中...")

    try:
        set_splash_message(splash, "メインウィンドウを読み込み中...")
        main_window_class = _resolve_main_window_class()
        set_splash_message(splash, "ユーザーインターフェースを準備中...")
        win = main_window_class()
        request = collect_startup_open_request(sys.argv)
        select_initial_workspace_tab(win, request.paths)
        win_size = win.size() if hasattr(win, "size") else None
        if not bool(getattr(win, "_ui_state_geometry_restored", False)):
            move_to_default_main_window_start_position(win, main_window_size=win_size)
        set_splash_message(splash, "表示を開始しています...")
        taskbar_hwnd = configure_windows_taskbar_before_show(win)
        win.show()
        configure_windows_taskbar_after_show(win, taskbar_hwnd)
        if hasattr(app, "processEvents"):
            app.processEvents()
        queue_startup_open_paths(
            win,
            sys.argv,
            splash,
            single_shot=QtCore.QTimer.singleShot,
            collect_request=lambda _argv: request,
        )
        if splash is not None:
            splash.finish(win)
        return app.exec()
    except Exception as exc:
        if splash is not None:
            splash.close()
        _LOG.exception("Unhandled exception during GUI startup or event loop")
        show_exception_dialog(type(exc), exc, exc.__traceback__, context="起動処理")
        return 1
