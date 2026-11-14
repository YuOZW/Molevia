from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from tests.qt_test_utils import make_qt_app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=False, disable_vtk_render=True)


class _DummyTimer:
    def isActive(self) -> bool:
        return False


class _DummyView:
    def clear_force_arrows(self) -> None:
        pass

    def clear_dipole_arrow(self) -> None:
        pass


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _make_key_event(qt_app, *, event_type, key, auto_repeat: bool = False):
    from PySide6 import QtCore, QtGui

    return QtGui.QKeyEvent(
        event_type,
        key,
        QtCore.Qt.KeyboardModifier.NoModifier,
        "",
        bool(auto_repeat),
        1,
    )


def test_tree_autorepeat_uses_retained_burst_transaction(monkeypatch, tmp_path: Path, qt_app) -> None:
    from PySide6 import QtCore, QtWidgets

    from molecule_editor.core import performance
    from molecule_editor.core.models import Atom, Molecule
    from molecule_editor.core.ux_responsiveness import flush_ux_responsiveness_summary, ux_responsiveness_trace_paths
    from molecule_editor.gui.main_window_tree_selection import MainWindowTreeSelectionMixin
    from molecule_editor.gui.main_window_view_state import MainWindowViewStateMixin

    class Window(QtWidgets.QWidget, MainWindowTreeSelectionMixin, MainWindowViewStateMixin):
        def __init__(self) -> None:
            super().__init__()
            self.tree = QtWidgets.QTreeWidget(self)
            self.molecules = [
                Molecule("mol-a", "", [Atom("C", 0.0, 0.0, 0.0)], [], "xyz"),
                Molecule("mol-b", "", [Atom("C", 1.0, 0.0, 0.0)], [], "xyz"),
                Molecule("mol-c", "", [Atom("C", 2.0, 0.0, 0.0)], [], "xyz"),
            ]
            self.items = []
            for index, mol in enumerate(self.molecules):
                item = QtWidgets.QTreeWidgetItem([mol.name])
                item.setData(0, QtCore.Qt.ItemDataRole.UserRole, index)
                self.tree.addTopLevelItem(item)
                self.items.append(item)
            self._animation_timer = _DummyTimer()
            self._animation_molecules = []
            self.view = _DummyView()
            self.displayed: list[str] = []
            self.side_text_updates = 0
            self.energy_syncs: list[str] = []
            self._initialize_tree_selection_coalescing()

        def _display_molecule_from_tree(self, mol, *, reset_camera: bool = False) -> None:
            del reset_camera
            self.displayed.append(mol.name)

        def _stop_frequency_animation(self, *, restore: bool = True) -> None:
            del restore

        def _apply_current_force_arrows(self) -> None:
            pass

        def _apply_current_dipole_arrow(self) -> None:
            pass

        def _update_tool_area(self, current) -> None:
            del current

        def _refresh_side_texts(self, *args, **kwargs) -> None:
            del args, kwargs
            self.side_text_updates += 1

        def _sync_energy_plot_selection(self, mol) -> None:
            self.energy_syncs.append(mol.name)

    performance.reset_perf_trace_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))
    win = Window()
    try:
        for item in win.items:
            event = _make_key_event(
                qt_app,
                event_type=QtCore.QEvent.Type.KeyPress,
                key=QtCore.Qt.Key.Key_Down,
                auto_repeat=True,
            )
            win._handle_tree_selection_navigation_event(win.tree, event)
            win.tree.setCurrentItem(item)
            win._on_tree_current_item_changed(item, None)

        assert win.displayed == []
        assert win.side_text_updates == 0
        assert win._tree_pending_display_item is win.items[-1]

        release = _make_key_event(
            qt_app,
            event_type=QtCore.QEvent.Type.KeyRelease,
            key=QtCore.Qt.Key.Key_Down,
            auto_repeat=False,
        )
        win._handle_tree_selection_navigation_event(win.tree, release)

        assert win.displayed == ["mol-c"]
        assert win.side_text_updates == 0, "side text is deferred outside the KeyRelease handler"

        win._flush_deferred_tree_side_text_refresh()
        assert win.side_text_updates == 1
        assert win.energy_syncs == ["mol-c"]

        summary = flush_ux_responsiveness_summary()
        assert summary["inputs"]["tree_navigation"]["count"] == 1
        assert summary["inputs"]["tree_navigation"]["coalesced_input_count"] >= 2
        paths = ux_responsiveness_trace_paths()
        rows = _read_jsonl(Path(paths["responsiveness_events_jsonl"]))
        assert {row["phase"] for row in rows if row["input_type"] == "tree_navigation"} >= {
            "input_received",
            "input_accepted",
            "first_feedback",
            "coalesced",
            "backlog",
            "state_commit",
            "settled",
        }
        with Path(paths["responsiveness_summary_csv"]).open(encoding="utf-8", newline="") as fh:
            summary_rows = list(csv.DictReader(fh))
        assert {row["input_type"] for row in summary_rows} == {"tree_navigation", "tree_navigation_final_commit"}
        burst_row = next(row for row in summary_rows if row["input_type"] == "tree_navigation")
        commit_row = next(row for row in summary_rows if row["input_type"] == "tree_navigation_final_commit")
        assert burst_row["burst_id"].startswith("tree_burst_")
        assert commit_row["input_category"] == "commit_after_burst"
        assert commit_row["parent_input_id"] == burst_row["input_id"]
        assert burst_row["commit_input_id"] == commit_row["input_id"]
    finally:
        win.close()
        performance.reset_perf_trace_for_tests()


def test_tree_key_release_not_wrapped_as_duplicate_qt_transaction(qt_app) -> None:
    from PySide6 import QtCore, QtGui, QtWidgets

    from molecule_editor.gui.error_reporter import _qt_input_transaction_type

    tree = QtWidgets.QTreeWidget()
    autorepeat = QtGui.QKeyEvent(
        QtCore.QEvent.Type.KeyPress,
        QtCore.Qt.Key.Key_Down,
        QtCore.Qt.KeyboardModifier.NoModifier,
        "",
        True,
        1,
    )
    release = QtGui.QKeyEvent(
        QtCore.QEvent.Type.KeyRelease,
        QtCore.Qt.Key.Key_Down,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    normal_press = QtGui.QKeyEvent(
        QtCore.QEvent.Type.KeyPress,
        QtCore.Qt.Key.Key_Down,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    assert _qt_input_transaction_type(tree, autorepeat) == ""
    assert _qt_input_transaction_type(tree, release) == ""
    assert _qt_input_transaction_type(tree, normal_press) == "tree_navigation"


def test_static_tree_navigation_v2_wiring_is_present() -> None:
    tree_text = (ROOT / "molecule_editor" / "gui" / "main_window_tree_selection.py").read_text(encoding="utf-8")
    lazy_text = (ROOT / "molecule_editor" / "core" / "gaussian_lazy.py").read_text(encoding="utf-8")
    ux_text = (ROOT / "molecule_editor" / "core" / "ux_responsiveness.py").read_text(encoding="utf-8")

    assert "ux_input_begin(" in tree_text
    assert "_finish_tree_navigation_burst" in tree_text
    assert "_schedule_deferred_tree_side_text_refresh" in tree_text
    assert "ux_input_settled_if_no_pending" in tree_text
    assert "gaussian_lazy_resolve_during_tree_navigation" in lazy_text
    assert "def ux_input_begin" in ux_text
    assert "def ux_input_context" in ux_text
