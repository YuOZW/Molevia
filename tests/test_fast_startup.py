from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import threading


ROOT = Path(__file__).resolve().parents[1]


def test_fresh_empty_window_stays_lightweight_and_can_query_native_status(tmp_path):
    # Check a real, fresh Qt process. The test runner itself may already have
    # imported NumPy or VTK, or loaded the optional C++ extension.
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    for key in ("MOLEVIA_VTK_PREWARM_POLICY", "MOLEVIA_REQUIRE_NATIVE", "MOLEVIA_DISABLE_NATIVE"):
        env.pop(key, None)
    for key in ("APP_SETTINGS", "PREFERENCES", "UI_STATE"):
        env[f"MOLEVIA_{key}_PATH"] = str(tmp_path / f"{key}.json")
    code = """
import sys
from molecule_editor import app
qt = app._create_application(["main.py"])
win = app._resolve_main_window_class()()
try:
    win.show()
    qt.processEvents()
    assert win.isVisible() and win.open_action.isEnabled()
    assert not win.view.is_initialized
    heavy = {'numpy', 'vtk', 'vtkmodules', 'molecule_editor.core.cube_math',
             'molecule_editor.core.orbital_grid', 'molecule_editor._molevia_native',
             'molecule_editor.core.mo_grid_cache', 'molecule_editor.gui.mo_compute_worker'}
    assert heavy.isdisjoint(sys.modules), heavy.intersection(sys.modules)
    assert win._vtk_prewarm_controller.policy == 'startup-file-only'
    assert not win._vtk_prewarm_controller._idle_timer.isActive()
    controller = win._ensure_mo_compute_controller()
    assert controller is win._ensure_mo_compute_controller()
    assert 'molecule_editor.gui.mo_compute_worker' in sys.modules
    from molecule_editor import native
    win._refresh_native_status_widget()
    assert win._native_status_label.text() == native.backend_status_label()
    assert win._native_status_label.toolTip() == native.backend_status_tooltip()
finally:
    win.close()
    qt.processEvents()
"""
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_windows_splash_can_be_restored_explicitly(monkeypatch):
    from molecule_editor.gui import splash_screen

    class App:
        def processEvents(self):
            pass

    monkeypatch.setenv("QT_QPA_PLATFORM", "windows:darkmode=0")
    monkeypatch.delenv("MOLEVIA_DISABLE_SPLASH", raising=False)
    monkeypatch.delenv("MOLEVIA_FORCE_SPLASH", raising=False)
    assert not splash_screen.should_show_startup_splash(App())
    monkeypatch.setenv("MOLEVIA_FORCE_SPLASH", "1")
    assert splash_screen.should_show_startup_splash(App())


def test_small_structure_reader_does_not_need_numpy():
    code = """
import sys
from molecule_editor.core.document_io import load_structure_documents
for path in ('sample_project/others/water.xyz', 'sample_project/gaussian_gjf/water_remote.gjf'):
    result = load_structure_documents(path)
    assert result.ok, result.error
    water, = result.molecules
    assert [atom.symbol for atom in water.atoms] == ['O', 'H', 'H']
    assert len(water.bonds) == 2
    assert 'numpy' not in sys.modules, path
"""
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_loader_reads_on_worker_and_delivers_in_order_on_gui_thread(monkeypatch, qtbot):
    from molecule_editor.gui import file_loader

    gui = threading.get_ident()
    reads = []
    deliveries = []
    read = file_loader.load_structure_documents

    def observe(path, **kwargs):
        reads.append(threading.get_ident())
        return read(path, **kwargs)

    monkeypatch.setattr(file_loader, "load_structure_documents", observe)
    loader = file_loader.StructureFileLoader()
    loader.resultReady.connect(lambda result: deliveries.append((threading.get_ident(), result.path, result.ok)))
    paths = [str(ROOT / "sample_project" / name) for name in ("others/water.xyz", "gaussian_gjf/water_remote.gjf")]
    with qtbot.waitSignal(loader.finished, timeout=10000):
        assert loader.start(paths)
        assert not loader.start(paths)
    assert len(reads) == 2 and all(thread != gui for thread in reads)
    assert deliveries == [(gui, path, True) for path in paths]
    assert not loader.is_running()


def test_modal_result_handler_does_not_nest_later_results_or_finish(monkeypatch, qtbot):
    from PySide6 import QtCore
    from molecule_editor.gui import file_loader

    release = threading.Event()
    events = []

    def read(path, **kwargs):
        if path == "second.xyz":
            release.wait(timeout=5)
        return file_loader.DocumentLoadResult(path=path, error="invalid")

    monkeypatch.setattr(file_loader, "load_structure_documents", read)
    loader = file_loader.StructureFileLoader()

    def handle(result):
        events.append(result.path)
        if result.path == "first.xyz":
            # Like QMessageBox.critical, process events while the parser
            # finishes. Only this callback may update the GUI until it returns.
            loop = QtCore.QEventLoop()
            limit = QtCore.QTimer(loop)
            limit.setSingleShot(True)
            limit.timeout.connect(loop.quit)
            limit.start(3000)
            loader._thread.finished.connect(loop.quit, QtCore.Qt.ConnectionType.QueuedConnection)
            release.set()
            loop.exec()
            events.append(("dialog closed", loader.is_running(), limit.isActive()))

    loader.resultReady.connect(handle)
    loader.finished.connect(lambda: events.append("finished"))
    with qtbot.waitSignal(loader.finished, timeout=10000):
        assert loader.start(["first.xyz", "second.xyz"])
    assert events == ["first.xyz", ("dialog closed", True, True), "second.xyz", "finished"]
    assert not loader.is_running()


def test_single_file_drop_cannot_interrupt_loading_or_reopen_a_closed_window(monkeypatch, qtbot, tmp_path):
    from PySide6 import QtWidgets
    from molecule_editor.gui import file_loader, main_window_file_actions
    from molecule_editor.gui.main_window import MainWindow

    monkeypatch.setenv("MOLEVIA_UI_STATE_PATH", str(tmp_path / "ui.json"))
    monkeypatch.setenv("MOLEVIA_VTK_PREWARM_POLICY", "never")
    started = threading.Event()
    release = threading.Event()
    reads = []

    def read(path, **kwargs):
        started.set()
        release.wait(timeout=5)
        return file_loader.DocumentLoadResult(path=path)

    monkeypatch.setattr(file_loader, "load_structure_documents", read)
    monkeypatch.setattr(main_window_file_actions, "read_structure_documents",
                        lambda path, options: reads.append(path) or [])
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", lambda *args: None)
    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    try:
        win.open_paths(["one.xyz", "two.xyz"], source="startup")
        qtbot.waitUntil(started.is_set, timeout=3000)
        win.open_paths(["drop.xyz"], source="user")
        assert not reads
        assert win._file_loading_active and win._file_loading_total == 2
        assert not win.open_action.isEnabled()
    finally:
        release.set()
        qtbot.waitUntil(lambda: not win._file_loader.is_running(), timeout=5000)
    assert win.close()
    win.open_paths(["late.xyz"], source="startup")
    assert not reads


def test_closing_at_first_synchronous_progress_event_prevents_read(monkeypatch, qtbot, tmp_path):
    from PySide6 import QtCore
    from molecule_editor.gui import main_window_file_actions
    from molecule_editor.gui.main_window import MainWindow

    monkeypatch.setenv("MOLEVIA_UI_STATE_PATH", str(tmp_path / "ui.json"))
    reads = []
    monkeypatch.setattr(main_window_file_actions, "read_structure_documents",
                        lambda path, options: reads.append(path) or [])
    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    QtCore.QTimer.singleShot(0, win.close)
    win.open_paths(["small.xyz"], asynchronous=False)
    assert not reads and not win.isVisible() and not win._file_loading_active


def test_close_during_parse_cancels_and_discards_late_results(monkeypatch, qtbot, tmp_path):
    from molecule_editor.gui import file_loader
    from molecule_editor.gui.main_window import MainWindow

    monkeypatch.setenv("MOLEVIA_UI_STATE_PATH", str(tmp_path / "ui.json"))
    monkeypatch.setenv("MOLEVIA_VTK_PREWARM_POLICY", "never")
    started = threading.Event()
    release = threading.Event()
    seen = []

    def blocking_read(path, *, options):
        seen.append(options.parser_cancel_token)
        started.set()
        release.wait(timeout=5)
        return file_loader.DocumentLoadResult(path=path)

    monkeypatch.setattr(file_loader, "load_structure_documents", blocking_read)
    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    received = []
    win._file_loader.resultReady.connect(received.append)
    try:
        win.open_paths(["sample.xyz", "second.xyz"], source="startup")
        qtbot.waitUntil(started.is_set, timeout=3000)
        assert not win.close()
        assert win.isVisible()
        assert seen[0].is_cancelled()
    finally:
        release.set()
        qtbot.waitUntil(lambda: not win._file_loader.is_running(), timeout=5000)
    assert not win.isVisible()
    assert not win.view.is_initialized
    assert len(seen) == 1
    assert not received


def test_source_launch_does_not_reregister_an_installed_exe(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from molecule_editor.gui import windows_file_association, windows_taskbar

    calls = []
    exe = tmp_path / "Molevia.exe"
    exe.touch()
    window = SimpleNamespace(winId=lambda: 123)
    monkeypatch.setattr(windows_taskbar, "_is_windows", lambda: True)
    monkeypatch.setattr(windows_taskbar, "resolve_molevia_launcher_path", lambda: exe)
    monkeypatch.setattr(windows_taskbar, "_configure_property_store", lambda hwnd, metadata: True)
    monkeypatch.setattr(windows_taskbar, "ensure_windows_start_menu_shortcut", lambda path: calls.append(("link", path)))
    monkeypatch.setattr(windows_file_association, "register_windows_file_types", lambda path: calls.append(("types", path)))
    monkeypatch.delenv(windows_taskbar.LAUNCHER_ENV_VAR, raising=False)
    assert windows_taskbar.configure_windows_taskbar_before_show(window) == 123
    assert not calls
    monkeypatch.setenv(windows_taskbar.LAUNCHER_ENV_VAR, str(tmp_path / "missing.exe"))
    assert windows_taskbar.configure_windows_taskbar_before_show(window) == 123
    assert not calls
    monkeypatch.setenv(windows_taskbar.LAUNCHER_ENV_VAR, str(exe))
    assert windows_taskbar.configure_windows_taskbar_before_show(window) == 123
    assert calls == [("link", exe), ("types", exe)]


def test_outline_export_and_smoothing_wrappers_load_on_demand():
    code = """
import sys
from molecule_editor import vtk_minimal as vtk
assert 'vtkmodules.vtkFiltersHybrid' not in sys.modules
assert 'vtkmodules.vtkImagingGeneral' not in sys.modules
for name in ('vtkPolyDataSilhouette', 'vtkRenderLargeImage', 'vtkImageGaussianSmooth'):
    cls = getattr(vtk, name)
    assert cls.__name__ == name and cls is getattr(vtk, name)
assert 'vtkmodules.vtkFiltersHybrid' in sys.modules
assert 'vtkmodules.vtkImagingGeneral' in sys.modules
"""
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_file_association_opens_real_structure_and_allows_input(qtbot, monkeypatch, tmp_path):
    from PySide6 import QtCore, QtWidgets

    from molecule_editor.app_gui_startup import queue_startup_open_paths
    from molecule_editor.gui.main_window import MainWindow
    from molecule_editor.native import backend_status_label

    monkeypatch.setenv("MOLEVIA_UI_STATE_PATH", str(tmp_path / "ui.json"))
    monkeypatch.setenv("MOLEVIA_VTK_PREWARM_POLICY", "startup-file-only")
    sample = tmp_path / "水 分子.xyz"
    sample.write_bytes((ROOT / "sample_project/others/water.xyz").read_bytes())
    win = MainWindow()
    qtbot.addWidget(win)
    rendered = []

    def observe(view):
        def end_frame(window, event):
            if view.molecule is not None and view.atom_actor is not None:
                rendered.append(view.atom_polydata.GetNumberOfPoints())

        view.render_window.AddObserver("EndEvent", end_frame)

    win.view.view_initialized.connect(observe)
    win.show()
    assert queue_startup_open_paths(win, ["main.py", str(sample)])
    qtbot.waitUntil(lambda: bool(win.molecules) and not win._file_loading_active, timeout=15000)
    assert win.open_action.isEnabled()
    assert len(win.molecules) == 1
    assert win.view.molecule is win.molecules[0]
    assert Path(win.view.molecule.path) == sample
    assert [(b.i, b.j) for b in win.view.molecule.bonds] == [(0, 1), (0, 2)]
    assert win.view.atom_polydata.GetNumberOfPoints() == 3
    assert win.view.atom_actor.GetVisibility()
    assert win._native_status_label.text() == backend_status_label()
    if QtWidgets.QApplication.platformName() == "windows" and os.environ.get("MOLEVIA_DISABLE_VTK_RENDER") != "1":
        qtbot.waitUntil(lambda: 3 in rendered, timeout=5000)
    bar = win.tabs.tabBar()
    for index in (1, 0):
        qtbot.mouseClick(bar, QtCore.Qt.MouseButton.LeftButton, pos=bar.tabRect(index).center())
        assert win.tabs.currentIndex() == index
    assert "0.9572" in win.coordinate_editor.toPlainText()
    win.select_all_action.trigger()
    assert set(win.view.selected_atoms) == {0, 1, 2}
    win.clear_selection_action.trigger()
    assert win.view.selected_atoms == []
    win.close()


def test_first_frame_updates_do_not_override_an_immediate_tab_click(qtbot):
    from types import SimpleNamespace
    from PySide6 import QtCore, QtWidgets
    from molecule_editor.gui.file_open_staging import schedule_file_open_post_first_visible_stage

    tabs = QtWidgets.QTabWidget()
    qtbot.addWidget(tabs)
    for title in ("分子表示", "座標情報"):
        tabs.addTab(QtWidgets.QWidget(), title)
    tabs.show()
    window = SimpleNamespace(tabs=tabs)
    item = QtWidgets.QTreeWidgetItem(["water.xyz"])
    schedule_file_open_post_first_visible_stage(window, item, "water.xyz")
    bar = tabs.tabBar()
    qtbot.mouseClick(bar, QtCore.Qt.MouseButton.LeftButton, pos=bar.tabRect(1).center())
    assert tabs.currentIndex() == 1
    qtbot.waitUntil(lambda: not window._pending_file_open_post_visible_stages)
    assert tabs.currentIndex() == 1
    # A subsequent file still activates 3D when the user did not change tabs.
    schedule_file_open_post_first_visible_stage(window, item, "water.xyz")
    qtbot.waitUntil(lambda: not window._pending_file_open_post_visible_stages)
    assert tabs.currentIndex() == 0


def test_direct_file_skips_the_saved_text_tab_but_empty_and_comparison_preserve_it():
    from types import SimpleNamespace
    from molecule_editor.app_gui_startup import select_initial_workspace_tab

    win = SimpleNamespace(_pending_restored_tab_index=1)
    select_initial_workspace_tab(win, ())
    assert win._pending_restored_tab_index == 1
    select_initial_workspace_tab(win, ("study.molevia-comparison",))
    assert win._pending_restored_tab_index == 1
    select_initial_workspace_tab(win, ("水 分子.xyz",))
    assert win._pending_restored_tab_index is None


def test_launch_probe_keeps_the_first_run_and_counts_the_one_second_boundary():
    from tools.measure_launch import summarize

    rows = [{"ready_ms": n} for n in (2100, 900, 1000, 950)]
    assert summarize(rows) == {
        "first_ms": 2100, "median_ms": 950, "max_ms": 2100, "within_1s": 3, "runs": rows,
    }
    assert summarize(rows[:1])["median_ms"] == 2100


def test_launch_probe_copies_saved_settings_and_isolates_its_writes(tmp_path, monkeypatch):
    from molecule_editor.config import constants
    from tools.measure_launch import _launch_environment

    sandbox = tmp_path / "計測用"
    sandbox.mkdir()
    monkeypatch.setenv("MOLEVIA_LAUNCHER_PATH", "Molevia.exe")
    monkeypatch.setenv("MOLEVIA_DISABLE_VTK_RENDER", "1")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    for key in ("APP_SETTINGS", "PREFERENCES", "UI_STATE"):
        src = tmp_path / f"{key}.json"
        src.write_text(key, encoding="utf-8")
        monkeypatch.setenv(f"MOLEVIA_{key}_PATH", str(src))
    monkeypatch.setattr(constants, "DEFAULT_APP_SETTINGS_PATH", tmp_path / "APP_SETTINGS.json")

    fresh = _launch_environment(sandbox, current_settings=False)
    assert not any(sandbox.iterdir())
    assert not {"MOLEVIA_LAUNCHER_PATH", "MOLEVIA_DISABLE_VTK_RENDER", "QT_QPA_PLATFORM"}.intersection(fresh)
    saved = _launch_environment(sandbox, current_settings=True)
    for key in ("APP_SETTINGS", "PREFERENCES", "UI_STATE"):
        dst = Path(saved[f"MOLEVIA_{key}_PATH"])
        assert dst.parent == sandbox and dst.read_text(encoding="utf-8") == key
        dst.write_text("modified", encoding="utf-8")
        assert (tmp_path / f"{key}.json").read_text(encoding="utf-8") == key
