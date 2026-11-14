from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.crystal_contact_highlighter import build_contact_highlight_plan, highlighted_contacts_to_custom_contacts


def test_contact_highlight_plan_converts_selection_to_overlay_contacts():
    mol = Molecule("m", "", [Atom("O", 0, 0, 0), Atom("H", 0, 0, 1), Atom("O", 0, 0, 2.5)])
    interactions = [
        {"type": "hbond", "atoms": (0, 1, 2), "line": (1, 2), "distance": 1.5, "label": "O-H...O"},
        {"type": "short_contact", "atoms": (0, 2), "line": (0, 2), "distance": 2.5},
    ]
    plan = build_contact_highlight_plan(mol, interactions, [0])
    assert plan.selected_atom_indices == (0, 1, 2)
    overlay = highlighted_contacts_to_custom_contacts(plan)
    assert overlay[0]["type"] == "selected"
    assert overlay[0]["original_type"] == "hbond"
    assert overlay[0]["line"] == (1, 2)
