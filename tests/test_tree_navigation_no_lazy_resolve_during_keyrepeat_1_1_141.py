from __future__ import annotations

import csv
import json
from pathlib import Path


def _events(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_gaussian_lazy_payloads_defer_during_tree_navigation_keyrepeat(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance
    from molecule_editor.core.gaussian_lazy import GaussianLazyDict, GaussianLazyList, GaussianLazyText
    from molecule_editor.core.ux_responsiveness import (
        flush_ux_responsiveness_summary,
        ux_input_accepted,
        ux_input_begin,
        ux_input_context,
        ux_input_first_feedback,
        ux_input_settled_if_no_pending,
        ux_responsiveness_trace_paths,
    )

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    calls: list[str] = []

    context = ux_input_begin("tree_navigation", input_name="KeyRepeat", burst_id="test-burst")
    with ux_input_context(context):
        ux_input_accepted(surface="tree_key_repeat")
        ux_input_first_feedback(surface="tree_highlight")
        lazy_list = GaussianLazyList("sample.log", 0, 10, "frequencies", resolver=lambda *args: calls.append("list") or [1, 2, 3])
        lazy_dict = GaussianLazyDict(
            "sample.log",
            0,
            10,
            "orbital_analysis",
            extra={"preview": "ok"},
            resolver=lambda *args: calls.append("dict") or {"orbitals": [1]},
        )
        lazy_text = GaussianLazyText("sample.log", 0, 10, "calculation_result_text", resolver=lambda *args: calls.append("text") or "details")

        assert list(lazy_list) == []
        assert len(lazy_list) == 0
        assert lazy_dict.get("preview") == "ok"
        assert "preview" in lazy_dict
        assert lazy_dict.copy() == {"preview": "ok"}
        assert str(lazy_text) == ""
        assert not lazy_list.is_resolved
        assert not lazy_dict.is_resolved
        assert not lazy_text.is_resolved
    ux_input_settled_if_no_pending(context, surface="tree_navigation_burst", reason="test")

    assert calls == []
    summary = flush_ux_responsiveness_summary()
    assert summary["inputs"]["tree_navigation"]["blocked_input_event_count"] == 0
    paths = ux_responsiveness_trace_paths()
    rows = _events(Path(paths["responsiveness_events_jsonl"]))
    assert not [row for row in rows if row["phase"] == "blocked"]
    assert [row for row in rows if row["phase"] == "settled"]

    performance.reset_perf_trace_for_tests()


def test_gaussian_lazy_payloads_resolve_during_tree_final_commit(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance
    from molecule_editor.core.gaussian_lazy import GaussianLazyDict, GaussianLazyList, GaussianLazyText
    from molecule_editor.core.ux_responsiveness import ux_input_context, ux_input_begin, ux_input_settled_if_no_pending

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    calls: list[str] = []
    context = ux_input_begin("tree_navigation_final_commit", input_category="commit_after_burst", input_name="FinalSelection")
    with ux_input_context(context):
        lazy_list = GaussianLazyList("sample.log", 0, 10, "frequencies", resolver=lambda *args: calls.append("list") or [1, 2, 3])
        lazy_dict = GaussianLazyDict("sample.log", 0, 10, "orbital_analysis", resolver=lambda *args: calls.append("dict") or {"orbitals": [1]})
        lazy_text = GaussianLazyText("sample.log", 0, 10, "calculation_result_text", resolver=lambda *args: calls.append("text") or "details")
        assert len(lazy_list) == 3
        assert lazy_dict["orbitals"] == [1]
        assert str(lazy_text) == "details"
    ux_input_settled_if_no_pending(context, surface="tree_navigation_final_commit", reason="test")

    assert calls == ["list", "dict", "text"]
    performance.reset_perf_trace_for_tests()


def test_tree_selection_queue_is_highlight_only_during_keyrepeat() -> None:
    source = Path("molecule_editor/gui/main_window_tree_selection.py").read_text(encoding="utf-8")
    assert "highlight_only_key_repeat" in source
    assert "flush_deferred_until_key_release" in source
    assert "timer.start(int(self._tree_selection_coalesce_delay_ms))" in source
    queue_block = source[source.index("def _queue_tree_selection_display"):source.index("def _should_defer_tree_selection_display")]
    assert "return" in queue_block.split("highlight_only_key_repeat", 1)[1]


def test_cif_lazy_block_display_is_deferred_during_tree_navigation() -> None:
    source = Path("molecule_editor/gui/cif_lazy_selection.py").read_text(encoding="utf-8")
    assert "tree_navigation_deferred_cif_lazy_block" in source
    assert "resolve_lazy_cif_block.deferred_tree_navigation" in source
    assert "should_defer_lazy_cif_block_resolution" in source
