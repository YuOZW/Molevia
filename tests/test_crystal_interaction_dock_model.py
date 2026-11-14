from molecule_editor.core.models import Atom, Molecule
from molecule_editor.crystal.contact_filters import ContactFilterOptions
from molecule_editor.gui.crystal_interaction_dock import CrystalInteractionDockModel


def test_crystal_interaction_dock_model_filters_and_highlights():
    mol = Molecule("m", "", [Atom("O", 0, 0, 0), Atom("H", 0, 0, 1), Atom("O", 0, 0, 2.5)])
    interactions = [
        {"type": "hbond", "atoms": (0, 1, 2), "line": (1, 2), "distance": 1.5},
        {"type": "short_contact", "atoms": (0, 2), "line": (0, 2), "distance": 2.5},
    ]
    model = CrystalInteractionDockModel()
    model.set_data(mol, interactions)
    model.apply_filter(ContactFilterOptions.from_strings(types="hbond"))
    assert len(model.filtered) == 1
    plan = model.highlight_plan([0])
    assert plan.selected_atom_indices == (0, 1, 2)
    assert "hbond" in model.csv()
