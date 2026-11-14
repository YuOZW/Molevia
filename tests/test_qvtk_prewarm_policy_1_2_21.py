from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from molecule_editor.config.app_settings import AppSettings
from molecule_editor.config.constants import DEFAULT_VTK_PREWARM_POLICY, VTK_PREWARM_POLICIES
from molecule_editor.gui.vtk_prewarm import normalize_vtk_prewarm_policy

ROOT = Path(__file__).resolve().parents[1]


def test_app_settings_roundtrip_and_normalize_vtk_prewarm_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    for policy in VTK_PREWARM_POLICIES:
        settings = AppSettings(vtk_prewarm_policy=policy)
        assert AppSettings.from_dict(settings.to_dict()).vtk_prewarm_policy == policy

    assert AppSettings.from_dict({"vtk_prewarm_policy": "invalid"}).vtk_prewarm_policy == DEFAULT_VTK_PREWARM_POLICY
    assert normalize_vtk_prewarm_policy("startup") == "startup-file-only"
    monkeypatch.setenv("MOLEVIA_VTK_PREWARM_POLICY", "never")
    assert normalize_vtk_prewarm_policy("idle") == "never"


def test_controller_idle_schedule_is_cancelled_by_user_input() -> None:
    QtCore = pytest.importorskip("PySide6.QtCore")
    QtGui = pytest.importorskip("PySide6.QtGui")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from molecule_editor.gui.vtk_prewarm import VtkPrewarmController

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    class Host:
        is_initialized = False

        def __init__(self) -> None:
            self.observer = None
            self.calls = 0

        def set_initialization_observer(self, callback):  # noqa: ANN001
            self.observer = callback

        def ensure_view(self):  # noqa: ANN201
            self.calls += 1
            if self.observer is not None:
                self.observer("materialize")
            self.is_initialized = True
            return self

    host = Host()
    parent = QtCore.QObject()
    controller = VtkPrewarmController(host, parent, policy="idle", idle_delay_msec=200)
    widget = QtWidgets.QWidget()
    try:
        assert controller.schedule_after_first_show() is True
        assert controller._idle_timer.isActive() is True
        event = QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_A, QtCore.Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(widget, event)
        assert controller._idle_timer.isActive() is False
        assert host.calls == 0
    finally:
        controller.shutdown()
        widget.deleteLater()
        app.processEvents()


def test_controller_startup_file_prewarm_is_synchronous_and_reused() -> None:
    QtCore = pytest.importorskip("PySide6.QtCore")
    pytest.importorskip("PySide6.QtWidgets")
    from molecule_editor.gui.vtk_prewarm import VtkPrewarmController

    class Host:
        is_initialized = False

        def __init__(self) -> None:
            self.observer = None
            self.calls = 0

        def set_initialization_observer(self, callback):  # noqa: ANN001
            self.observer = callback

        def ensure_view(self):  # noqa: ANN201
            self.calls += 1
            if self.is_initialized:
                if self.observer is not None:
                    self.observer("reuse")
                return self
            if self.observer is not None:
                self.observer("materialize")
            self.is_initialized = True
            return self

    host = Host()
    parent = QtCore.QObject()
    controller = VtkPrewarmController(host, parent, policy="startup-file-only")
    try:
        assert controller.prewarm_for_startup_file() is True
        assert host.is_initialized is True
        assert host.calls == 1
        assert controller.prewarm_for_startup_file() is True
        assert host.calls == 1
    finally:
        controller.shutdown()


def test_never_policy_does_not_prewarm_startup_file() -> None:
    QtCore = pytest.importorskip("PySide6.QtCore")
    pytest.importorskip("PySide6.QtWidgets")
    from molecule_editor.gui.vtk_prewarm import VtkPrewarmController

    class Host:
        is_initialized = False

        def set_initialization_observer(self, callback):  # noqa: ANN001
            self.observer = callback

        def ensure_view(self):  # noqa: ANN201
            raise AssertionError("never policy must not construct the view")

    parent = QtCore.QObject()
    controller = VtkPrewarmController(Host(), parent, policy="never")
    try:
        assert controller.prewarm_for_startup_file() is False
    finally:
        controller.shutdown()


def test_startup_loader_begins_before_synchronous_qvtk_prewarm() -> None:
    from molecule_editor.gui.main_window_file_actions import MainWindowFileActionsMixin

    order: list[str] = []

    class Loader:
        def is_running(self) -> bool:
            return False

        def start(self, paths):  # noqa: ANN001, ANN201
            assert paths == ["sample.xyz"]
            order.append("loader")
            return True

    class Controller:
        def prewarm_for_startup_file(self) -> bool:
            order.append("prewarm")
            return True

    class Dummy:
        _file_loader = Loader()
        _vtk_prewarm_controller = Controller()

        def _should_load_paths_async(self, paths, *, source="user"):  # noqa: ANN001
            return True

        def _show_file_open_loading_feedback(self, paths, *, asynchronous, source="user"):  # noqa: ANN001
            order.append("feedback")

        def _prewarm_startup_molecule_view(self):
            return MainWindowFileActionsMixin._prewarm_startup_molecule_view(self)

        def statusBar(self):  # noqa: ANN201
            raise AssertionError("busy branch should not be used")

    MainWindowFileActionsMixin._open_paths_impl(Dummy(), ["sample.xyz"], source="startup")
    assert order == ["feedback", "loader", "prewarm"]


def test_source_integrates_prewarm_with_first_show_dialog_and_shutdown() -> None:
    main_window = (ROOT / "molecule_editor" / "gui" / "main_window.py").read_text(encoding="utf-8")
    file_actions = (ROOT / "molecule_editor" / "gui" / "main_window_file_actions.py").read_text(encoding="utf-8")
    view_state = (ROOT / "molecule_editor" / "gui" / "main_window_view_state.py").read_text(encoding="utf-8")
    preference_helpers = (ROOT / "molecule_editor" / "gui" / "vtk_prewarm_preferences.py").read_text(encoding="utf-8")
    assert "VtkPrewarmController" in main_window
    assert "controller.schedule_after_first_show()" in main_window
    assert "controller.schedule_for_file_dialog()" in file_actions
    assert "controller.prewarm_for_startup_file()" in file_actions
    assert "QTimer.singleShot(0, self._prewarm_startup_molecule_view)" not in file_actions
    assert "shutdown_vtk_prewarm(self)" in view_state
    assert "controller.shutdown()" in preference_helpers


def test_prewarm_module_has_no_vtk_import() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "vtk_prewarm.py").read_text(encoding="utf-8")
    assert "import vtkmodules" not in source
    assert "from vtkmodules" not in source


def test_preferences_expose_vtk_prewarm_policy() -> None:
    pages = (ROOT / "molecule_editor" / "gui" / "preferences" / "pages.py").read_text(encoding="utf-8")
    dialog = (ROOT / "molecule_editor" / "gui" / "preferences" / "dialog.py").read_text(encoding="utf-8")
    helpers = (ROOT / "molecule_editor" / "gui" / "vtk_prewarm_preferences.py").read_text(encoding="utf-8")
    assert "VTK_PREWARM_POLICIES" in pages
    assert "VTK事前準備" in pages
    assert "vtk_prewarm_policy=advanced.vtk_prewarm_policy()" in dialog
    assert "apply_vtk_prewarm_preference" in helpers
