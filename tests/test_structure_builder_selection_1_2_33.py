from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from molecule_editor.builder.state import BuilderState
from molecule_editor.core.models import Atom, Bond


@dataclass(frozen=True)
class FakeBlock:
    source: str
    block_id: str
    name: str
    atoms: tuple[Atom, ...]
    bonds: tuple[Bond, ...]
    central_atom_index: int = 0
    leaving_hydrogen_index: int | None = None


def _block() -> FakeBlock:
    return FakeBlock(
        "functional_groups",
        "selection_fixture",
        "Selection fixture",
        (
            Atom("C", 0.0, 0.0, 0.0),
            Atom("H", 1.0, 0.0, 0.0),
            Atom("O", 3.0, 0.0, 0.0),
            Atom("H", 4.0, 0.0, 0.0),
        ),
        (Bond(0, 1), Bond(0, 2), Bond(2, 3)),
        central_atom_index=0,
        leaving_hydrogen_index=1,
    )


def test_every_clicked_atom_becomes_the_only_green_selection() -> None:
    block = _block()
    state = BuilderState.from_block(block, initialized=True)

    for atom_index in range(len(block.atoms)):
        state, _action = state.with_preview_atom_click(block, atom_index)
        assert state.selected_atom_index == atom_index
        if block.atoms[atom_index].symbol == "H":
            assert state.pending_leaving_hydrogen_index == atom_index
            assert state.leaving_hydrogen_index is None


def test_hydrogen_then_adjacent_atom_creates_exactly_one_red_green_pair() -> None:
    block = _block()
    state = BuilderState.from_block(block, initialized=True)

    state, action = state.with_preview_atom_click(block, 3)
    assert action == "hydrogen_selected"
    assert state.selected_atom_index == 3
    assert state.leaving_hydrogen_index is None

    state, action = state.with_preview_atom_click(block, 2)
    assert action == "attachment_pair_selected"
    assert state.selected_atom_index == 2
    assert state.leaving_hydrogen_index == 3
    assert state.pending_leaving_hydrogen_index is None


def test_hydrogen_then_nonadjacent_atom_never_creates_a_pair() -> None:
    block = _block()
    state = BuilderState.from_block(block, initialized=True)

    state, _action = state.with_preview_atom_click(block, 1)
    state, action = state.with_preview_atom_click(block, 3)

    assert action == "hydrogen_selected"
    assert state.selected_atom_index == 3
    assert state.leaving_hydrogen_index is None
    assert state.pending_leaving_hydrogen_index == 3


def test_builder_gui_disables_component_double_click_and_hides_explanation() -> None:
    pytest.importorskip("PySide6")
    pytest.importorskip("vtkmodules")
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")
    from PySide6 import QtWidgets
    from molecule_editor.gui.structure_builder import StructureBuilderDialog

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    dialog = StructureBuilderDialog()
    try:
        assert dialog.preview_view.allow_double_click_component_selection is False
        assert dialog.status_label.isHidden()
        assert dialog.status_label.text() == ""
    finally:
        dialog.close()
        app.processEvents()


def test_periodic_table_has_no_leading_label_column() -> None:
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
        index = selector.periodic_grid.indexOf(selector._element_buttons["H"])
        _row, column, _row_span, _column_span = selector.periodic_grid.getItemPosition(index)
        assert column == 0
        left, _top, _right, _bottom = selector.periodic_grid.getContentsMargins()
        assert left == 0
    finally:
        selector.close()
        app.processEvents()


def test_builder_source_wires_selection_contract_without_explanatory_footer() -> None:
    source = (Path(__file__).resolve().parents[1] / "molecule_editor/gui/structure_builder.py").read_text(encoding="utf-8")
    assert "allow_double_click_component_selection = False" in source
    assert "building_layout.addWidget(self.status_label)" not in source
