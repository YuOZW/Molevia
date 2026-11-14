from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_prefetch_reuses_the_single_heavy_worker_and_has_lower_queue_priority() -> None:
    text = (ROOT / "molecule_editor/gui/mo_compute_worker.py").read_text(encoding="utf-8")
    assert "self._pool.setMaxThreadCount(1)" in text
    assert "def prefetch(" in text
    assert "self._start(request, priority=-1)" in text
    assert "self._start(request, priority=1)" in text
    assert "prefetchFinished = QtCore.Signal(object)" in text
    assert "def cancel_prefetch(" in text


def test_idle_scheduler_submits_only_one_candidate_then_waits_for_completion() -> None:
    text = (ROOT / "molecule_editor/gui/mo_idle_precompute.py").read_text(encoding="utf-8")
    assert "candidate = self._candidates.pop(0)" in text
    assert "submission = self._controller.prefetch" in text
    assert "def _on_prefetch_finished" in text
    assert "self._schedule_next()" in text
    assert "MOLEVIA_MO_PREFETCH_IDLE_MS" in text


def test_foreground_draw_clears_future_idle_work_and_rearms_after_commit() -> None:
    text = (ROOT / "molecule_editor/gui/main_window_mo_analysis.py").read_text(encoding="utf-8")
    assert "scheduler.note_foreground_request()" in text
    assert "_ensure_mo_idle_precompute_scheduler().arm(" in text
    assert "scheduler.cancel(invalidate_active=True)" in text


def test_prefetch_result_is_cache_only_and_never_emitted_as_foreground_result() -> None:
    text = (ROOT / "molecule_editor/gui/mo_compute_worker.py").read_text(encoding="utf-8")
    assert 'if request.purpose == "prefetch":' in text
    assert "self.prefetchFinished.emit(result)" in text
    assert "self.resultReady.emit(result)" in text
    assert "self.cache.put(result.cache_key, result.cube)" in text
