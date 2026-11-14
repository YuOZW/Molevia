from __future__ import annotations

import csv
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.qt_test_utils import make_qt_app


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=False, disable_vtk_render=True)


class _Tabs:
    def __init__(self, index: int = 2) -> None:
        self.index = index

    def currentIndex(self) -> int:
        return self.index


class _Tree:
    def currentItem(self):  # noqa: ANN201
        return None


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_side_text_refresh_is_deferred_out_of_latency_sensitive_input(monkeypatch, tmp_path: Path, qt_app) -> None:
    from PySide6 import QtWidgets

    from molecule_editor.core import performance
    from molecule_editor.core.models import Atom, Molecule
    from molecule_editor.core.ux_responsiveness import (
        flush_ux_responsiveness_summary,
        ux_input_accepted,
        ux_input_transaction,
        ux_responsiveness_trace_paths,
    )
    from molecule_editor.gui.main_window_view_state import MainWindowViewStateMixin

    class Window(QtWidgets.QWidget, MainWindowViewStateMixin):
        def __init__(self) -> None:
            super().__init__()
            self.view = SimpleNamespace(molecule=Molecule("mol", "", [Atom("C", 0.0, 0.0, 0.0)], [], "xyz"))
            self.tabs = _Tabs(2)
            self.tree = _Tree()
            self.coordinate_editor = QtWidgets.QPlainTextEdit(self)
            self.summary_text = QtWidgets.QPlainTextEdit(self)
            self.calculation_text = QtWidgets.QPlainTextEdit(self)
            self.apply_coordinate_button = QtWidgets.QPushButton(self)
            self._coordinate_text_updating = False
            self._current_tree_summary = None
            self.summary_calls = 0
            self.workspace_calls = 0
            self.action_calls = 0

        def _document_capabilities(self, mol):  # noqa: ANN001, ANN201
            return SimpleNamespace(coordinate_text_editable=True)

        def _side_text_molecule_summary_text(self, mol):  # noqa: ANN001, ANN201
            self.summary_calls += 1
            return f"summary for {mol.name}"

        def _calculation_result_text_for_current_item(self) -> str:
            return "calculation"

        def _apply_workspace_for_current_molecule(self) -> None:
            self.workspace_calls += 1

        def _update_actions_enabled(self) -> None:
            self.action_calls += 1

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))
    win = Window()
    try:
        with ux_input_transaction("file_open_async_result", input_name="loaded"):
            ux_input_accepted(surface="file_loader")
            win._refresh_side_texts(update_coordinate=False)
            assert win.summary_calls == 0
            assert win.summary_text.toPlainText() == ""
            assert win.workspace_calls == 1
            assert win.action_calls == 1
            assert win._side_text_deferred_refresh_pending is True
            win._flush_deferred_side_text_refresh()

        assert win.summary_calls == 1
        assert win.summary_text.toPlainText() == "summary for mol"
        summary = flush_ux_responsiveness_summary()
        assert summary["inputs"]["file_open_async_result"]["count"] == 1
        paths = ux_responsiveness_trace_paths()
        events = _read_jsonl(Path(paths["responsiveness_events_jsonl"]))
        phases = [event["phase"] for event in events if event["input_type"] == "file_open_async_result"]
        assert "visual_commit_requested" in phases
        assert "visual_commit_done" in phases
        assert "settled" in phases
        with Path(paths["responsiveness_summary_csv"]).open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        assert rows and rows[-1]["input_type"] == "file_open_async_result"
        assert rows[-1]["input_to_visual_commit_ms"] != ""
    finally:
        win.close()
        performance.reset_perf_trace_for_tests()


def test_static_side_panel_idle_refresh_wiring_is_present() -> None:
    root = Path(__file__).resolve().parents[1]
    side_text = (root / "molecule_editor" / "gui" / "main_window_side_text.py").read_text(encoding="utf-8")
    view_state = (root / "molecule_editor" / "gui" / "main_window_view_state.py").read_text(encoding="utf-8")
    tree_selection = (root / "molecule_editor" / "gui" / "main_window_tree_selection.py").read_text(encoding="utf-8")

    assert "def _schedule_deferred_side_text_refresh" in side_text
    assert "side_panel_idle_refresh" in side_text
    assert "force_immediate" in view_state
    assert "refresh_side_texts_during_input" in view_state
    assert "_tree_deferred_side_text_input_metadata" in tree_selection
    assert "tree_deferred_side_text_complete" in tree_selection
