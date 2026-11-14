from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_async_mo_worker_has_single_heavy_thread_and_stale_guard() -> None:
    text = (ROOT / "molecule_editor" / "gui" / "mo_compute_worker.py").read_text(encoding="utf-8")
    assert "QThreadPool" in text
    assert "setMaxThreadCount(1)" in text
    assert "vtkRenderer" not in text
    assert "vtkActor" not in text
    assert "raw_result.request_id != self._latest_request_id" in text
    assert "current_key != request.cache_key" in text
    assert "self._pending_request = request" in text


def test_main_window_mo_path_is_cache_first_and_commits_after_worker_signal() -> None:
    text = (ROOT / "molecule_editor" / "gui" / "main_window_mo_analysis.py").read_text(encoding="utf-8")
    assert "controller.request(mol, target, grid_options)" in text
    assert "submission.cache_hit" in text
    assert "_on_mo_compute_result" in text
    assert "raw_result.stale" in text
    assert "self.view.attach_cube(cube, isovalue=iso if iso > 0.0 else None)" in text


def test_main_window_no_longer_contains_synchronous_mo_generation_body() -> None:
    main = (ROOT / "molecule_editor" / "gui" / "main_window.py").read_text(encoding="utf-8")
    assert "MainWindowMoAnalysisMixin" in main
    assert "def _draw_fchk_orbital_from_dialog" not in main
    assert "make_fchk_orbital_preview_cube" not in main
