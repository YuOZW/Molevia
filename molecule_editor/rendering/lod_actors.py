from __future__ import annotations

from typing import Optional

from molecule_editor.core.models import Molecule
from molecule_editor.core.startup_trace import startup_mark
from molecule_editor.rendering.lod import interactive_bond_tube_sides_for_counts, should_reduce_bond_tubes_during_interaction


def build_interactive_bond_lod_actor(
    molecule: Molecule,
    *,
    display_mode: str,
    color_mode: str,
    style_mode: str,
    bond_order_display_mode: str,
    source_polydata: object | None = None,
    source_n_lines: int | None = None,
) -> Optional[object]:
    """Build the low-resolution tube-bond actor used only while rotating.

    When the main actor already owns source line polydata, reuse it rather than
    regenerating endpoints and cells for the interaction actor.
    """

    if not should_reduce_bond_tubes_during_interaction(len(molecule.atoms), len(molecule.bonds), display_mode):
        return None
    from molecule_editor.rendering.bonds import make_batched_bond_actor, make_bond_actor_from_polydata

    if source_polydata is not None:
        segment_count = int(source_n_lines if source_n_lines is not None else source_polydata.GetNumberOfLines())
        startup_mark(
            "bond_geometry_polydata_reused",
            consumer="interactive_lod",
            segment_count=segment_count,
        )
        actor, _use_tubes = make_bond_actor_from_polydata(
            source_polydata,
            display_mode,
            segment_count,
            color_mode,
            style_mode,
            bond_tube_sides_override=interactive_bond_tube_sides_for_counts(len(molecule.atoms), len(molecule.bonds)),
        )
    else:
        actor = make_batched_bond_actor(
            molecule,
            display_mode,
            color_mode,
            style_mode,
            bond_order_display_mode,
            bond_tube_sides_override=interactive_bond_tube_sides_for_counts(len(molecule.atoms), len(molecule.bonds)),
        )
    if actor is not None:
        actor.SetVisibility(False)
    return actor
