from __future__ import annotations

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.rendering.geometry_update import (
    geometry_only_refresh_decision,
    geometry_refresh_signature,
)


def _signature(molecule: Molecule):
    return geometry_refresh_signature(
        molecule,
        display_mode="Ball and Stick",
        color_mode="Element",
        style_mode="Default",
        bond_order_display_mode="Standard",
        atom_label_mode="none",
        outline_emphasis_enabled=False,
    )


def test_overlay_layer_toggle_invalidates_geometry_only_scene_reuse() -> None:
    molecule = Molecule(
        name="Overlay",
        path="",
        atoms=[Atom("C", 0.0, 0.0, 0.0)],
        source_format="overlay",
        metadata={
            "overlay_layers": [
                {"name": "reference", "visible": True, "color": [30, 80, 180], "opacity": 1.0},
                {"name": "mobile", "visible": False, "color": [180, 60, 30], "opacity": 1.0},
            ],
            "overlay_display_atom_layers": [0],
            "atom_colors_u8": [(30, 80, 180)],
        },
    )
    before = _signature(molecule)

    molecule.metadata["overlay_layers"][0]["visible"] = False
    molecule.metadata["overlay_layers"][1]["visible"] = True
    molecule.metadata["overlay_display_atom_layers"] = [1]
    molecule.metadata["atom_colors_u8"] = [(180, 60, 30)]
    after = _signature(molecule)

    assert before is not None and after is not None
    assert before != after
    assert geometry_only_refresh_decision(before, after).allowed is False
