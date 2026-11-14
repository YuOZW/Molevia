from __future__ import annotations

import pytest
from PySide6 import QtCore

from molecule_editor.core.models import Atom, Molecule
from tests.test_file_open_staging_1_1_143 import _StageWindow
from tests.test_tree_summary_lazy_1_1_103 import _DummyWindow, qapp  # noqa: F401


def _mol(name: str) -> Molecule:
    return Molecule(
        name=name,
        path="",
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 1.0)],
        source_format="xyz",
    )


def test_detached_hierarchy_is_attached_with_one_model_insertion(qapp) -> None:  # noqa: ANN001
    window = _DummyWindow()
    insertions: list[tuple[int, int]] = []
    window.tree.model().rowsInserted.connect(
        lambda _parent, first, last: insertions.append((int(first), int(last)))
    )

    window._add_file_group("trajectory.xyz", [_mol(f"frame-{i}") for i in range(40)], activate=False)

    assert window.tree.topLevelItemCount() == 1
    assert window.tree.topLevelItem(0).childCount() == 40
    assert insertions == [(0, 0)]


def test_document_registration_invalidates_shared_index_once(qapp) -> None:  # noqa: ANN001
    window = _DummyWindow()
    calls = 0

    def mark_dirty() -> None:
        nonlocal calls
        calls += 1
        window._view_center_key_index_dirty = True

    window._mark_view_center_key_index_dirty = mark_dirty  # type: ignore[method-assign]
    window._add_file_group("trajectory.xyz", [_mol(f"frame-{i}") for i in range(25)], activate=False)

    assert calls == 1
    assert len(window.molecules) == 25


def test_activate_false_preserves_existing_user_selection(qapp) -> None:  # noqa: ANN001
    window = _DummyWindow()
    first = _mol("first")
    window._add_file_group("first.xyz", [first], activate=True)
    selected = window.tree.currentItem()

    window._add_file_group("background.xyz", [_mol("a"), _mol("b")], activate=False)

    assert window.tree.currentItem() is selected
    assert window.tree.topLevelItemCount() == 2


def test_batch_rolls_back_tree_documents_and_selection_when_activation_fails(qapp) -> None:  # noqa: ANN001
    window = _DummyWindow()
    original = _mol("original")
    window._add_file_group("original.xyz", [original], activate=True)
    selected = window.tree.currentItem()
    before_molecules = list(window.molecules)
    before_mol_items = dict(window._mol_tree_items)
    before_file_items = dict(window._file_tree_items)

    def explode(_mol, reset_camera=False):  # noqa: ANN001, ANN202
        raise RuntimeError("display failed")

    window._display_molecule_from_tree = explode  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="display failed"):
        window._add_file_group("broken.xyz", [_mol("broken-a"), _mol("broken-b")], activate=True)

    assert window.tree.topLevelItemCount() == 1
    assert window.tree.currentItem() is selected
    assert window.molecules == before_molecules
    assert window._mol_tree_items == before_mol_items
    assert window._file_tree_items == before_file_items


def test_post_visible_tool_and_side_updates_coalesce_to_latest_group(qapp) -> None:  # noqa: ANN001
    window = _StageWindow()
    first = _mol("first")
    second = _mol("second")

    window._add_file_group("first.xyz", [first], activate=True)
    window._add_file_group("second.xyz", [second], activate=True)

    pending = getattr(window, "_pending_file_open_post_visible_stages", [])
    assert len(pending) == 1
    assert pending[0]["file_path"] == "second.xyz"
    assert pending[0]["coalesced_count"] == 2
    assert window.tool_area_calls == 0

    window._drain_pending_file_open_post_first_visible_stages_for_tests()

    assert window.tool_area_calls == 1
    assert window.side_text_calls == 1
    assert window.tab_indices == [0]
    assert window.tree.currentItem().text(0) == "second.xyz"


def test_tree_signals_are_suppressed_during_programmatic_batch_activation(qapp) -> None:  # noqa: ANN001
    window = _DummyWindow()
    changes: list[tuple[object, object]] = []
    window.tree.currentItemChanged.connect(lambda current, previous: changes.append((current, previous)))

    window._add_file_group("batch.xyz", [_mol("one"), _mol("two")], activate=True)

    assert changes == []
    root = window.tree.topLevelItem(0)
    assert window.tree.currentItem() is root
    assert root.data(0, QtCore.Qt.UserRole) is not None
