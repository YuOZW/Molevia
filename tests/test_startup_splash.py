from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from types import SimpleNamespace


def test_should_show_startup_splash_respects_headless_and_env(monkeypatch) -> None:
    from molecule_editor.gui.splash_screen import should_show_startup_splash

    fake_app = SimpleNamespace(processEvents=lambda: None)

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.delenv("MOLEVIA_FORCE_SPLASH", raising=False)
    monkeypatch.delenv("MOLEVIA_DISABLE_SPLASH", raising=False)
    assert not should_show_startup_splash(fake_app)

    monkeypatch.setenv("MOLEVIA_FORCE_SPLASH", "1")
    assert should_show_startup_splash(fake_app)

    monkeypatch.setenv("MOLEVIA_DISABLE_SPLASH", "1")
    assert not should_show_startup_splash(fake_app)


def test_main_displays_startup_splash_when_enabled(monkeypatch) -> None:
    from molecule_editor import app as app_module

    events: dict[str, object] = {}

    class DummyApp:
        def __init__(self, argv: list[str]) -> None:
            events["argv"] = list(argv)

        def setApplicationName(self, name: str) -> None:
            events["app_name"] = name

        def setApplicationVersion(self, version: str) -> None:
            events["app_version"] = version

        def processEvents(self) -> None:
            events["process_events"] = int(events.get("process_events", 0)) + 1

        def exec(self) -> int:
            events["exec_called"] = True
            return 0

    class DummyWindow:
        def __init__(self) -> None:
            events["window_constructed"] = True

        def show(self) -> None:
            events["window_shown"] = True

    class DummySplash:
        def __init__(self) -> None:
            self.messages: list[str] = []
            self.shown = False
            self.finished = False
            events["splash"] = self

        def show(self) -> None:
            self.shown = True

        def finish(self, window: object) -> None:
            self.finished = True
            events["splash_finished_for"] = window

        def close(self) -> None:
            events["splash_closed"] = True

    monkeypatch.setattr(app_module, "configure_logging", lambda: "dummy.log")
    monkeypatch.setattr(app_module, "configure_windows_app_id", lambda: None)
    monkeypatch.setattr(app_module, "_install_qt_message_filter", lambda: None)
    monkeypatch.setattr(app_module, "install_exception_hook", lambda: None)
    monkeypatch.setattr(app_module, "install_wheel_value_change_guard", lambda _app: None)
    monkeypatch.setattr(app_module, "apply_current_app_icon", lambda _app: None)
    monkeypatch.setattr(app_module, "install_app_icon_theme_sync", lambda _app: None)
    monkeypatch.setattr(app_module, "MainWindow", DummyWindow)
    # Keep the real QApplication available to pytest-qt during event processing.
    monkeypatch.setattr(app_module, "QtWidgets", SimpleNamespace(QApplication=DummyApp))
    monkeypatch.setattr(app_module, "should_show_startup_splash", lambda _app: True)
    monkeypatch.setattr(app_module, "create_startup_splash", DummySplash)
    monkeypatch.setattr(app_module, "set_splash_message", lambda splash, msg: splash.messages.append(msg))
    monkeypatch.setattr(
        app_module,
        "collect_startup_open_request",
        lambda _argv: SimpleNamespace(has_paths=False, paths=()),
    )
    monkeypatch.setattr(app_module.sys, "argv", ["main.py"])

    assert app_module.main() == 0
    splash = events["splash"]
    assert isinstance(splash, DummySplash)
    assert splash.shown
    assert splash.finished
    assert events["window_shown"] is True
    assert splash.messages == [
        "Moleviaを起動中...",
        "メインウィンドウを読み込み中...",
        "ユーザーインターフェースを準備中...",
        "表示を開始しています...",
    ]


def test_splash_and_main_window_use_same_startup_position() -> None:
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtWidgets
    from molecule_editor.gui.splash_screen import move_to_default_main_window_start_position

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    splash_like = QtWidgets.QWidget()
    main_like = QtWidgets.QWidget()
    main_like.resize(1420, 920)
    try:
        splash_pos = move_to_default_main_window_start_position(splash_like)
        main_pos = move_to_default_main_window_start_position(main_like, main_window_size=main_like.size())

        assert splash_pos == main_pos
        assert splash_like.pos() == main_like.pos()
    finally:
        splash_like.close()
        main_like.close()
        app.processEvents()
        # In offscreen CI, explicitly shut down a QApplication created only for
        # this geometry helper test so the process does not linger after all
        # assertions have passed.
        if QtWidgets.QApplication.instance() is app:
            app.quit()
