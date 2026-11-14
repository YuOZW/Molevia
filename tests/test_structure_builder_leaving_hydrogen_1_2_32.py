from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

from molecule_editor.builder.commands import attach_building_block_command
from molecule_editor.builder.presentation import (
    FUNCTIONAL_GROUP_ICON_SCALE,
    FUNCTIONAL_GROUP_ICON_SIZE,
    PERIODIC_GEOMETRY_ICON_SCALE,
    PERIODIC_GEOMETRY_ICON_SIZE,
)
from molecule_editor.builder.state import BuilderState
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.gui.builder.attachment_legacy import _build_attachment_h_plan, apply_building_block_to_atom


@dataclass(frozen=True)
class FakeBlock:
    source: str
    block_id: str
    name: str
    atoms: tuple[Atom, ...]
    bonds: tuple[Bond, ...]
    central_atom_index: int = 0
    leaving_hydrogen_index: int | None = None


def _terminal_hydrogens(item: dict, atom_index: int) -> list[int]:
    atoms = item.get("atoms", [])
    bonds = item.get("bonds", [])
    degree = [0 for _ in atoms]
    neighbors: list[int] = []
    for bond in bonds:
        i, j = int(bond["i"]), int(bond["j"])
        degree[i] += 1
        degree[j] += 1
        if i == atom_index:
            neighbors.append(j)
        elif j == atom_index:
            neighbors.append(i)
    return [
        idx
        for idx in neighbors
        if atoms[idx].get("symbol") == "H" and degree[idx] == 1
    ]


def test_builder_icon_scales_match_requested_multipliers() -> None:
    assert PERIODIC_GEOMETRY_ICON_SCALE == 1.2
    assert PERIODIC_GEOMETRY_ICON_SIZE == (106, 71)
    assert FUNCTIONAL_GROUP_ICON_SCALE == 2.0
    assert FUNCTIONAL_GROUP_ICON_SIZE == (176, 118)


def test_all_builder_configs_define_a_valid_default_leaving_hydrogen() -> None:
    root = Path(__file__).resolve().parents[1] / "molecule_editor"
    configurations = (
        (root / "builder_elements.json", "geometry_templates"),
        (root / "functional_groups.json", "groups"),
    )
    for path, key in configurations:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert int(data["version"]) >= 3
        for item in data[key]:
            assert "leaving_hydrogen_index" in item, item.get("id")
            central = int(item.get("central_atom_index", item.get("connection_atom_index", 0)))
            candidates = _terminal_hydrogens(item, central)
            configured = item["leaving_hydrogen_index"]
            if candidates:
                assert int(configured) in candidates, item.get("id")
            else:
                assert configured is None, item.get("id")


def test_builder_state_h_then_adjacent_atom_selects_attachment_pair() -> None:
    block = FakeBlock(
        "functional_groups",
        "methyl",
        "Methyl",
        (
            Atom("C", 0.0, 0.0, 0.0),
            Atom("H", 1.0, 0.0, 0.0),
            Atom("H", -1.0, 0.0, 0.0),
        ),
        (Bond(0, 1), Bond(0, 2)),
        central_atom_index=0,
        leaving_hydrogen_index=1,
    )
    state = BuilderState.from_block(block, initialized=True)
    assert state.selected_atom_index == 0
    assert state.leaving_hydrogen_index == 1

    state, action = state.with_preview_atom_click(block, 2)
    assert action == "hydrogen_selected"
    assert state.pending_leaving_hydrogen_index == 2
    assert state.leaving_hydrogen_index is None
    assert state.selected_atom_index == 2

    state, action = state.with_preview_atom_click(block, 0)
    assert action == "attachment_pair_selected"
    assert state.pending_leaving_hydrogen_index is None
    assert state.selected_atom_index == 0
    assert state.leaving_hydrogen_index == 2


def test_builder_state_nonadjacent_second_click_selects_only_the_new_atom() -> None:
    block = FakeBlock(
        "functional_groups",
        "two_centers",
        "Two centers",
        (
            Atom("C", 0.0, 0.0, 0.0),
            Atom("H", 1.0, 0.0, 0.0),
            Atom("C", 3.0, 0.0, 0.0),
        ),
        (Bond(0, 1), Bond(0, 2)),
        central_atom_index=0,
        leaving_hydrogen_index=1,
    )
    state = BuilderState.from_block(block, initialized=True)
    state, _ = state.with_preview_atom_click(block, 1)
    state, action = state.with_preview_atom_click(block, 2)
    assert action == "attachment_atom_selected"
    assert state.pending_leaving_hydrogen_index is None
    assert state.leaving_hydrogen_index is None
    assert state.selected_atom_index == 2


def test_attachment_plan_prioritizes_the_configured_leaving_hydrogen() -> None:
    target = Molecule(
        "target",
        "",
        [Atom("C", 0.0, 0.0, 0.0), Atom("H", 1.0, 0.0, 0.0)],
        [Bond(0, 1)],
    )
    block = FakeBlock(
        "periodic_table",
        "c_xh4",
        "CH4",
        (
            Atom("C", 0.0, 0.0, 0.0),
            Atom("H", 1.0, 0.0, 0.0),
            Atom("H", -1.0, 0.0, 0.0),
            Atom("H", 0.0, 1.0, 0.0),
            Atom("H", 0.0, -1.0, 0.0),
        ),
        (Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4)),
        central_atom_index=0,
        leaving_hydrogen_index=2,
    )

    plan = _build_attachment_h_plan(target, 1, block, 0, preferred_leaving_hydrogen_index=2)

    assert plan.drop_block_h == {2}
    assert plan.desired_h_count == 3


def test_attach_command_forwards_and_records_the_selected_leaving_hydrogen() -> None:
    block = FakeBlock(
        "functional_groups",
        "methyl",
        "Methyl",
        (Atom("C", 0.0, 0.0, 0.0), Atom("H", 1.0, 0.0, 0.0)),
        (Bond(0, 1),),
        leaving_hydrogen_index=1,
    )
    calls: list[tuple[int, int, int | None]] = []

    def apply(mol, target, selected_block, selected_atom, leaving_hydrogen):  # noqa: ANN001
        calls.append((target, selected_atom, leaving_hydrogen))
        mol.atoms[0].symbol = "N"

    command = attach_building_block_command(0, block, 0, apply, leaving_hydrogen_index=1)
    mol = Molecule("m", "", [Atom("C", 0.0, 0.0, 0.0)], [])

    assert command.apply(mol) is True
    assert calls == [(0, 0, 1)]
    assert command.metadata["leaving_hydrogen_index"] == 1


def test_attach_command_keeps_legacy_four_argument_callback_compatible() -> None:
    block = FakeBlock(
        "functional_groups",
        "methyl",
        "Methyl",
        (Atom("C", 0.0, 0.0, 0.0), Atom("H", 1.0, 0.0, 0.0)),
        (Bond(0, 1),),
        leaving_hydrogen_index=1,
    )
    calls: list[tuple[int, int]] = []

    def legacy_apply(mol, target, selected_block, selected_atom):  # noqa: ANN001
        calls.append((target, selected_atom))
        mol.atoms[0].symbol = "N"

    command = attach_building_block_command(
        0,
        block,
        0,
        legacy_apply,
        leaving_hydrogen_index=1,
    )
    mol = Molecule("m", "", [Atom("C", 0.0, 0.0, 0.0)], [])

    assert command.apply(mol) is True
    assert calls == [(0, 0)]
    assert command.metadata["leaving_hydrogen_index"] == 1


def test_attachment_omits_the_exact_selected_leaving_hydrogen() -> None:
    target = Molecule(
        "target",
        "",
        [Atom("C", 0.0, 0.0, 0.0), Atom("H", 1.0, 0.0, 0.0)],
        [Bond(0, 1)],
    )
    block = FakeBlock(
        "periodic_table",
        "c_xh4",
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

    apply_building_block_to_atom(
        target,
        1,
        block,
        selected_atom_index=0,
        leaving_hydrogen_index=3,
    )

    appended_h_charges = sorted(
        round(float(atom.charge), 6)
        for atom in target.atoms
        if atom.symbol == "H"
    )
    assert appended_h_charges == [0.1, 0.2, 0.4]
