from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from molecule_editor.builder.state import BuilderState
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.gui.builder.attachment_legacy import (
    _build_attachment_h_plan,
    apply_building_block_to_atom,
)


@dataclass(frozen=True)
class FakeBlock:
    source: str
    block_id: str
    name: str
    atoms: tuple[Atom, ...]
    bonds: tuple[Bond, ...]
    central_atom_index: int = 0
    leaving_hydrogen_index: int | None = None


def _branched_block() -> FakeBlock:
    return FakeBlock(
        "functional_groups",
        "auto_leaving_h_fixture",
        "Auto leaving H fixture",
        (
            Atom("C", 0.0, 0.0, 0.0),
            Atom("H", 1.0, 0.0, 0.0, 0.1),
            Atom("H", -1.0, 0.0, 0.0, 0.2),
            Atom("O", 0.0, 2.0, 0.0),
            Atom("H", 0.0, 3.0, 0.0, 0.3),
            Atom("N", 0.0, -2.0, 0.0),
        ),
        (
            Bond(0, 1),
            Bond(0, 2),
            Bond(0, 3),
            Bond(3, 4),
            Bond(0, 5),
        ),
        central_atom_index=0,
        leaving_hydrogen_index=2,
    )


def test_non_hydrogen_click_auto_selects_an_attached_terminal_hydrogen() -> None:
    block = _branched_block()
    state = BuilderState.from_block(block, initialized=True)

    state, action = state.with_preview_atom_click(block, 0)

    assert action == "attachment_atom_selected_with_leaving_hydrogen"
    assert state.selected_atom_index == 0
    # Prefer the configured leaving H when it belongs to the clicked atom.
    assert state.leaving_hydrogen_index == 2
    assert state.pending_leaving_hydrogen_index is None


def test_non_hydrogen_click_uses_its_own_terminal_hydrogen_not_a_nonadjacent_one() -> None:
    block = _branched_block()
    state = BuilderState.from_block(block, initialized=True)

    state, action = state.with_preview_atom_click(block, 3)

    assert action == "attachment_atom_selected_with_leaving_hydrogen"
    assert state.selected_atom_index == 3
    assert state.leaving_hydrogen_index == 4
    assert state.pending_leaving_hydrogen_index is None


def test_non_hydrogen_without_hydrogen_stays_green_without_red_selection() -> None:
    block = _branched_block()
    state = BuilderState.from_block(block, initialized=True)

    state, action = state.with_preview_atom_click(block, 5)

    assert action == "attachment_atom_selected"
    assert state.selected_atom_index == 5
    assert state.leaving_hydrogen_index is None
    assert state.pending_leaving_hydrogen_index is None


def test_hydrogen_then_nonadjacent_non_hydrogen_never_keeps_the_nonadjacent_pair() -> None:
    block = _branched_block()
    state = BuilderState.from_block(block, initialized=True)

    state, _action = state.with_preview_atom_click(block, 1)
    state, action = state.with_preview_atom_click(block, 3)

    assert action == "attachment_atom_selected_with_leaving_hydrogen"
    assert state.selected_atom_index == 3
    # H1 is not bonded to O3. O3 therefore selects only its own H4.
    assert state.leaving_hydrogen_index == 4
    assert state.pending_leaving_hydrogen_index is None


def test_explicit_red_hydrogen_is_always_in_the_block_drop_plan() -> None:
    block = FakeBlock(
        "periodic_table",
        "isolated_ch4",
        "CH4",
        (
            Atom("C", 0.0, 0.0, 0.0),
            Atom("H", 1.0, 0.0, 0.0, 0.1),
            Atom("H", -1.0, 0.0, 0.0, 0.2),
            Atom("H", 0.0, 1.0, 0.0, 0.3),
            Atom("H", 0.0, -1.0, 0.0, 0.4),
        ),
        (Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4)),
        central_atom_index=0,
        leaving_hydrogen_index=3,
    )
    target = Molecule("target", "", [Atom("C", 0.0, 0.0, 0.0)], [])

    plan = _build_attachment_h_plan(
        target,
        0,
        block,
        0,
        preferred_leaving_hydrogen_index=3,
    )

    assert 3 in plan.drop_block_h


def test_attachment_removes_the_red_hydrogen_even_when_legacy_valence_would_keep_all_h() -> None:
    block = FakeBlock(
        "periodic_table",
        "isolated_ch4",
        "CH4",
        (
            Atom("C", 0.0, 0.0, 0.0),
            Atom("H", 1.0, 0.0, 0.0, 0.1),
            Atom("H", -1.0, 0.0, 0.0, 0.2),
            Atom("H", 0.0, 1.0, 0.0, 0.3),
            Atom("H", 0.0, -1.0, 0.0, 0.4),
        ),
        (Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4)),
        central_atom_index=0,
        leaving_hydrogen_index=3,
    )
    target = Molecule("target", "", [Atom("C", 0.0, 0.0, 0.0)], [])

    apply_building_block_to_atom(
        target,
        0,
        block,
        selected_atom_index=0,
        leaving_hydrogen_index=3,
    )

    h_charges = sorted(round(float(atom.charge), 6) for atom in target.atoms if atom.symbol == "H")
    assert 0.3 not in h_charges
    assert h_charges == [0.1, 0.2, 0.4]


def test_periodic_table_layout_expands_columns_and_removes_right_margin() -> None:
    source = (Path(__file__).resolve().parents[1] / "molecule_editor/gui/structure_builder.py").read_text(encoding="utf-8")

    assert "outer.setContentsMargins(0, 8, 0, 8)" in source
    assert "grid.setColumnStretch(col, 1)" in source
    assert "QtWidgets.QSizePolicy.Policy.Expanding" in source


def test_periodic_table_fills_available_width_when_qt_is_available() -> None:
    pytest.importorskip("PySide6")
    pytest.importorskip("vtkmodules")
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")
    from PySide6 import QtWidgets
    from molecule_editor.gui.structure_builder import PeriodicGeometrySelector

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    selector = PeriodicGeometrySelector()
    try:
        _left, _top, right, _bottom = selector.layout().getContentsMargins()
        assert right == 0
        assert all(selector.periodic_grid.columnStretch(col) == 1 for col in range(18))
        assert selector._element_buttons["H"].sizePolicy().horizontalPolicy() == QtWidgets.QSizePolicy.Policy.Expanding
    finally:
        selector.close()
        app.processEvents()
