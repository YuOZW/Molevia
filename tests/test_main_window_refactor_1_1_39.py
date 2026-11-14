from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_main_window_status_and_startup_helpers_are_split() -> None:
    main_text = (ROOT / "molecule_editor/gui/main_window.py").read_text(encoding="utf-8")
    status_text = (ROOT / "molecule_editor/gui/main_window_status.py").read_text(encoding="utf-8")
    startup_text = (ROOT / "molecule_editor/gui/main_window_startup.py").read_text(encoding="utf-8")

    assert "MainWindowStatusMixin" in main_text
    assert "MainWindowStartupMixin" in main_text
    assert "def statusBar" not in main_text
    assert "class MainWindowStatusMixin" in status_text
    assert "def statusBar" in status_text
    assert "def _initialize_file_loading_state" in startup_text
    assert "StructureFileLoader" in startup_text


def test_app_runtime_and_startup_dispatch_are_split_but_wrappers_remain() -> None:
    app_text = (ROOT / "molecule_editor/app.py").read_text(encoding="utf-8")
    runtime_text = (ROOT / "molecule_editor/app_runtime.py").read_text(encoding="utf-8")
    startup_text = (ROOT / "molecule_editor/app_gui_startup.py").read_text(encoding="utf-8")

    assert "from molecule_editor.app_runtime import" in app_text
    assert "from molecule_editor.app_gui_startup import queue_startup_open_paths" in app_text
    assert "def _install_qt_message_filter" in app_text
    assert "def _create_application" in app_text
    assert "def install_qt_message_filter" in runtime_text
    assert "def create_application" in runtime_text
    assert "def queue_startup_open_paths" in startup_text
