from __future__ import annotations

from pathlib import Path

import pytest

from tests.qt_test_utils import make_qt_app

ROOT = Path(__file__).resolve().parents[1]
MAIN_WINDOW = ROOT / "molecule_editor" / "gui" / "main_window.py"
VIEW_STATE = ROOT / "molecule_editor" / "gui" / "main_window_view_state.py"
TREE_SELECTION = ROOT / "molecule_editor" / "gui" / "main_window_tree_selection.py"
INPUT_EVENTS = ROOT / "molecule_editor" / "gui" / "main_window_input_events.py"


def test_main_window_installs_tree_navigation_event_filter_and_timer() -> None:
    main_text = MAIN_WINDOW.read_text(encoding="utf-8")
    tree_text = TREE_SELECTION.read_text(encoding="utf-8")
    input_text = INPUT_EVENTS.read_text(encoding="utf-8")

    assert "_initialize_tree_selection_coalescing()" in main_text
    assert "self.tree.installEventFilter(self)" in main_text
    assert "self.tree.viewport().installEventFilter(self)" in main_text
    assert "_tree_selection_coalesce_timer" in tree_text
    assert "_flush_coalesced_tree_selection" in tree_text
    assert "getattr(self, \"_handle_tree_selection_navigation_event\", None)" in input_text
    assert "tree_navigation_handler(watched, event)" in input_text
    assert "event.isAutoRepeat()" in tree_text


def test_tree_current_item_changed_debounces_only_autorepeat_display() -> None:
    tree_text = TREE_SELECTION.read_text(encoding="utf-8")
    start = tree_text.index("    def _on_tree_current_item_changed")
    end = tree_text.index("    def _apply_tree_selection_final_commit", start)
    body = tree_text[start:end]

    assert "_should_defer_tree_selection_display(current, kind)" in body
    assert "_queue_tree_selection_display(current, mol, kind)" in body
    assert "_apply_tree_selection_display(current, mol, kind)" in body
    assert "_refresh_side_texts()" not in body
    assert "_refresh_side_texts()" in tree_text


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=False, disable_vtk_render=True)


class _DummyTimer:
    def isActive(self) -> bool:
        return False


class _DummyView:
    def __init__(self) -> None:
        self.force_arrows_cleared = 0
        self.dipole_arrow_cleared = 0

    def clear_force_arrows(self) -> None:
        self.force_arrows_cleared += 1

    def clear_dipole_arrow(self) -> None:
        self.dipole_arrow_cleared += 1


def test_autorepeat_tree_selection_coalesces_to_last_item(qt_app) -> None:
    from PySide6 import QtCore, QtWidgets

    from molecule_editor.core.models import Atom, Molecule
    from molecule_editor.gui.main_window_tree_selection import MainWindowTreeSelectionMixin
    from molecule_editor.gui.main_window_view_state import MainWindowViewStateMixin

    class Window(QtWidgets.QWidget, MainWindowTreeSelectionMixin, MainWindowViewStateMixin):
        def __init__(self) -> None:
            super().__init__()
            self.tree = QtWidgets.QTreeWidget(self)
            layout = QtWidgets.QVBoxLayout(self)
            layout.addWidget(self.tree)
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
            self._current_tree_summary = None
            self._animation_timer = _DummyTimer()
            self._animation_molecules = []
            self.view = _DummyView()
            self.displayed: list[tuple[str, bool]] = []
            self.tool_updates: list[str] = []
            self.side_text_updates = 0
            self.energy_syncs: list[str] = []
            self.frequency_stop_count = 0
            self._initialize_tree_selection_coalescing()

        def _display_molecule_from_tree(self, mol, *, reset_camera: bool = False) -> None:
            self.displayed.append((mol.name, reset_camera))

        def _stop_frequency_animation(self, *, restore: bool = True) -> None:
            del restore
            self.frequency_stop_count += 1

        def _apply_current_force_arrows(self) -> None:
            pass

        def _apply_current_dipole_arrow(self) -> None:
            pass

        def _update_tool_area(self, current) -> None:
            self.tool_updates.append(current.text(0))

        def _refresh_side_texts(self, *args, **kwargs) -> None:
            del args, kwargs
            self.side_text_updates += 1

        def _sync_energy_plot_selection(self, mol) -> None:
            self.energy_syncs.append(mol.name)

    win = Window()
    try:
        win._tree_key_autorepeat_active = True
        win.tree.setCurrentItem(win.items[0])
        win._on_tree_current_item_changed(win.items[0], None)
        win.tree.setCurrentItem(win.items[1])
        win._on_tree_current_item_changed(win.items[1], win.items[0])
        win.tree.setCurrentItem(win.items[2])
        win._on_tree_current_item_changed(win.items[2], win.items[1])

        assert win.displayed == []
        assert win.side_text_updates == 0
        assert win._tree_pending_display_item is win.items[2]

        win._flush_coalesced_tree_selection()

        assert win.displayed == [("mol-c", False)]
        assert win.tool_updates == ["mol-c"]
        assert win.side_text_updates == 1
        assert win.energy_syncs == ["mol-c"]
        assert win.frequency_stop_count == 1
        assert win._tree_pending_display_item is None
    finally:
        win.close()


def test_mouse_or_non_autorepeat_selection_flushes_immediately_and_cancels_stale_pending(qt_app) -> None:
    from PySide6 import QtCore, QtWidgets

    from molecule_editor.core.models import Atom, Molecule
    from molecule_editor.gui.main_window_tree_selection import MainWindowTreeSelectionMixin
    from molecule_editor.gui.main_window_view_state import MainWindowViewStateMixin

    class Window(QtWidgets.QWidget, MainWindowTreeSelectionMixin, MainWindowViewStateMixin):
        def __init__(self) -> None:
            super().__init__()
            self.tree = QtWidgets.QTreeWidget(self)
            self.molecules = [
                Molecule("mol-a", "", [Atom("C", 0.0, 0.0, 0.0)], [], "xyz"),
                Molecule("mol-b", "", [Atom("C", 1.0, 0.0, 0.0)], [], "xyz"),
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

        def _sync_energy_plot_selection(self, mol) -> None:
            del mol

    win = Window()
    try:
        win._tree_key_autorepeat_active = True
        win.tree.setCurrentItem(win.items[0])
        win._on_tree_current_item_changed(win.items[0], None)
        assert win._tree_pending_display_item is win.items[0]

        win._tree_key_autorepeat_active = False
        win._tree_mouse_selection_active = True
        win.tree.setCurrentItem(win.items[1])
        win._on_tree_current_item_changed(win.items[1], win.items[0])

        assert win.displayed == ["mol-b"]
        assert win._tree_pending_display_item is None
        win._flush_coalesced_tree_selection()
        assert win.displayed == ["mol-b"]
    finally:
        win.close()
