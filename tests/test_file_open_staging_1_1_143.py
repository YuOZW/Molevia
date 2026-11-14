from __future__ import annotations

import json
from pathlib import Path

from PySide6 import QtCore

from molecule_editor.core.models import Atom, Molecule
from tests.test_add_file_group_chunked_tree_population_1_1_132 import _gaussian_step
from tests.test_tree_summary_lazy_1_1_103 import _DummyWindow, qapp  # noqa: F401


class _StageWindow(_DummyWindow):
    def __init__(self) -> None:
        super().__init__()
        self.displayed: list[Molecule] = []
        self.tool_area_calls = 0
        self.side_text_calls = 0
        self.tab_indices: list[int] = []
        self._file_tree_population_chunk_threshold_value = 8
        self._file_tree_population_chunk_size_value = 4
        self.tabs = self

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        self.tab_indices.append(int(index))

    def _display_molecule_from_tree(self, mol, reset_camera=False):  # noqa: ANN001, ANN201
        self.displayed.append(mol)

    def _update_tool_area(self, item):  # noqa: ANN001, ANN201
        self.tool_area_calls += 1

    def _refresh_side_texts(self, update_coordinate=True):  # noqa: ANN001, ANN201
        self.side_text_calls += 1


def _simple_mol(name: str = "simple") -> Molecule:
    return Molecule(
        name=name,
        path="simple.xyz",
        atoms=[Atom("C", 0.0, 0.0, 0.0)],
        source_format="xyz",
    )


def _read_events(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_first_structure_visible_before_post_first_visible_ui_stage(qapp) -> None:  # noqa: ANN001
    window = _StageWindow()
    mol = _simple_mol()

    window._add_file_group("simple.xyz", [mol], activate=True)

    assert window.displayed == [mol]
    assert window.tool_area_calls == 0
    assert window.side_text_calls == 0
    assert window.tab_indices == []
    assert getattr(window, "_pending_file_open_post_visible_stages", [])

    window._drain_pending_file_open_post_first_visible_stages_for_tests()

    assert window.tool_area_calls == 1
    assert window.side_text_calls == 1
    assert window.tab_indices == [0]
    assert not getattr(window, "_pending_file_open_post_visible_stages", [])


def test_large_file_first_visible_precedes_full_tree_population_and_post_ui(qapp) -> None:  # noqa: ANN001
    window = _StageWindow()
    mols = [_gaussian_step(i) for i in range(1, 21)]

    window._add_file_group("big.out", mols, activate=True)

    assert window.displayed and window.displayed[-1] is mols[-1]
    assert getattr(window, "_pending_file_tree_population_jobs", [])
    assert getattr(window, "_pending_file_open_post_visible_stages", [])
    assert window.side_text_calls == 0

    window._drain_pending_file_open_post_first_visible_stages_for_tests()
    assert window.side_text_calls == 1
    assert getattr(window, "_pending_file_tree_population_jobs", [])

    window._drain_pending_file_tree_population_for_tests()
    assert not getattr(window, "_pending_file_tree_population_jobs", [])


def test_file_open_first_visible_trace_is_separate_from_parent(monkeypatch, tmp_path: Path, qapp) -> None:  # noqa: ANN001
    from molecule_editor.core import performance, ux_responsiveness
    from molecule_editor.core.ux_responsiveness import ux_input_accepted, ux_input_transaction, ux_responsiveness_trace_paths

    performance.reset_perf_trace_for_tests()
    ux_responsiveness.reset_ux_responsiveness_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))

    window = _StageWindow()
    mol = _simple_mol("trace")
    with ux_input_transaction("file_open_async_result", input_name="trace.xyz", path="trace.xyz"):
        ux_input_accepted(surface="loader_result_ready")
        window._add_file_group("trace.xyz", [mol], activate=True)
        window._drain_pending_file_open_post_first_visible_stages_for_tests()

    paths = ux_responsiveness_trace_paths()
    events = _read_events(Path(paths["responsiveness_events_jsonl"]))
    input_types = {event["input_type"] for event in events}
    assert "file_open_async_result" in input_types
    assert "file_open_first_structure_visible" in input_types

    parent_events = [event for event in events if event["input_type"] == "file_open_async_result"]
    parent_surfaces = [event.get("metadata", {}).get("surface") for event in parent_events]
    assert "file_tree_root_added" in parent_surfaces
    assert "file_open_first_structure_visible_linked" in parent_surfaces
    assert "file_open_post_first_visible_ui_scheduled" in parent_surfaces
    assert "file_open_post_first_visible_ui_complete" in parent_surfaces

    first_events = [event for event in events if event["input_type"] == "file_open_first_structure_visible"]
    assert first_events
    assert any(event.get("metadata", {}).get("parent_input_id") for event in first_events)
    assert any(event.get("metadata", {}).get("surface") == "first_structure_visible" for event in first_events)


def test_file_open_staging_static_contract() -> None:
    root = Path(__file__).resolve().parents[1]
    file_tree = (root / "molecule_editor" / "gui" / "main_window_file_tree.py").read_text(encoding="utf-8")
    staging = (root / "molecule_editor" / "gui" / "file_open_staging.py").read_text(encoding="utf-8")
    analyzer = (root / "tools" / "analyze_ux_trace.py").read_text(encoding="utf-8")

    assert "file_open_first_structure_visible" in file_tree
    assert "schedule_file_open_post_first_visible_stage" in file_tree
    assert "file_open_post_first_visible_ui" in staging
    assert "File open async staging" in analyzer
