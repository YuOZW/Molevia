from __future__ import annotations

import json
from pathlib import Path


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_gaussian_lazy_resolve_defers_when_it_occurs_inside_tree_navigation(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core import performance
    from molecule_editor.core.gaussian_lazy import GaussianLazyDict, GaussianLazyList, GaussianLazyText
    from molecule_editor.core.ux_responsiveness import (
        flush_ux_responsiveness_summary,
        ux_input_accepted,
        ux_input_context,
        ux_input_begin,
        ux_input_first_feedback,
        ux_input_settled_if_no_pending,
        ux_responsiveness_trace_paths,
    )

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    context = ux_input_begin("tree_navigation", input_name="KeyRepeat", burst_id="test-burst")
    with ux_input_context(context):
        ux_input_accepted(surface="tree_key_repeat")
        ux_input_first_feedback(surface="tree_highlight")
        lazy_list = GaussianLazyList("sample.log", 0, 10, "frequencies", resolver=lambda *args: [1, 2, 3])
        lazy_dict = GaussianLazyDict("sample.log", 0, 10, "orbital_analysis", resolver=lambda *args: {"orbitals": [1]})
        lazy_text = GaussianLazyText("sample.log", 0, 10, "calculation_result_text", resolver=lambda *args: "details")
        assert len(lazy_list) == 0
        assert lazy_dict.get("orbitals") is None
        assert str(lazy_text) == ""
        assert not lazy_list.is_resolved
        assert not lazy_dict.is_resolved
        assert not lazy_text.is_resolved
    ux_input_settled_if_no_pending(context, surface="tree_navigation_burst", reason="test")

    summary = flush_ux_responsiveness_summary()
    assert summary["inputs"]["tree_navigation"]["blocked_input_event_count"] == 0
    rows = _read_jsonl(Path(ux_responsiveness_trace_paths()["responsiveness_events_jsonl"]))
    blocked = [row for row in rows if row["phase"] == "blocked"]
    assert blocked == []

    performance.reset_perf_trace_for_tests()
