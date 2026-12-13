from __future__ import annotations

from types import SimpleNamespace

import pytest


def test_main_dispatches_startup_paths_with_startup_source(monkeypatch) -> None:
    pytest.importorskip("PySide6")
    from molecule_editor import app as app_module

    events: dict[str, object] = {}
    order: list[str] = []

    class DummyApp:
        def __init__(self, argv: list[str]) -> None:
            events["argv"] = list(argv)

        def setApplicationName(self, name: str) -> None:
            events["app_name"] = name

        def exec(self) -> int:
            events["exec_called"] = True
            return 0

    class DummyWindow:
        def __init__(self) -> None:
            self.open_calls: list[tuple[list[str], dict[str, object]]] = []
            events["window"] = self

        def show(self) -> None:
            events["window_shown"] = True
            order.append("show")

        def open_paths(self, paths: list[str], **kwargs: object) -> None:
            order.append("open")
            self.open_calls.append((list(paths), dict(kwargs)))

    monkeypatch.setattr(app_module, "configure_logging", lambda: "dummy.log")
    monkeypatch.setattr(app_module, "configure_windows_app_id", lambda: None)
    monkeypatch.setattr(app_module, "_install_qt_message_filter", lambda: None)
    monkeypatch.setattr(app_module, "install_exception_hook", lambda: None)
    monkeypatch.setattr(app_module, "install_wheel_value_change_guard", lambda _app: None)
    monkeypatch.setattr(app_module, "apply_current_app_icon", lambda _app: None)
    monkeypatch.setattr(app_module, "install_app_icon_theme_sync", lambda _app: None)
    monkeypatch.setattr(app_module, "MainWindow", DummyWindow)
    # Keep the real Qt classes available to pytest-qt during event processing.
    monkeypatch.setattr(app_module, "QtWidgets", SimpleNamespace(QApplication=DummyApp))
    timer = SimpleNamespace(singleShot=lambda _ms, fn: fn())
    monkeypatch.setattr(app_module, "QtCore", SimpleNamespace(QTimer=timer))
    monkeypatch.setattr(
        app_module,
        "collect_startup_open_request",
        lambda _argv: SimpleNamespace(has_paths=True, paths=("sample.xyz",)),
    )
    monkeypatch.setattr(app_module.sys, "argv", ["main.py", "sample.xyz"])

    assert app_module.main() == 0
    window = events["window"]
    assert isinstance(window, DummyWindow)
    assert window.open_calls == [(["sample.xyz"], {"source": "startup"})]
    assert order == ["show", "open"]

