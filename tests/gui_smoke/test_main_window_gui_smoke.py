from __future__ import annotations

from pathlib import Path
import time

import pytest

from tests.qt_test_utils import make_qt_app

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True)


def test_main_window_opens_sample_xyz_and_keeps_molecule_tab(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        sample = ROOT / "sample_project" / "others" / "water.xyz"
        assert sample.exists()
        win.open_paths([str(sample)], asynchronous=False)
        assert win.molecules
        assert win.tabs.currentIndex() == 0

        current = win.tree.currentItem()
        assert current is not None
        # Re-selecting a tree item must update the displayed structure without
        # stealing the user's current tab selection.
        if win.tabs.count() > 1:
            win.tabs.setCurrentIndex(1)
            before = win.tabs.currentIndex()
            win.tree.setCurrentItem(current)
            qt_app.processEvents()
            assert win.tabs.currentIndex() == before
    finally:
        win.close()


def test_startup_source_open_starts_async_loading(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        sample = ROOT / "sample_project" / "others" / "water.xyz"
        assert sample.exists()
        win.open_paths([str(sample)], source="startup")
        assert win._file_loading_active is True
    finally:
        win._file_loader.cancel()
        deadline = time.perf_counter() + 5.0
        while win._file_loader.is_running() and time.perf_counter() < deadline:
            qt_app.processEvents()
            time.sleep(0.005)
        win.close()


def test_key_dialogs_construct_without_showing(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow
    from molecule_editor.gui.job_dashboard import JobDashboardDialog
    from molecule_editor.gui.surface_map_dialog import SurfaceMapDialog

    win = MainWindow()
    dialogs = []
    try:
        dialogs.append(JobDashboardDialog(parent=win))
        dialogs.append(SurfaceMapDialog(parent=win))
        for dialog in dialogs:
            assert dialog.windowTitle()
    finally:
        for dialog in dialogs:
            dialog.close()
        win.close()
