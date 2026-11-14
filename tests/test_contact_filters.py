from molecule_editor.core.models import Atom, Molecule
from molecule_editor.crystal.contact_filters import ContactFilterOptions, filter_interactions, interactions_to_csv, summarize_filtered_interactions


def test_filter_interactions_by_type_distance_and_elements():
    mol = Molecule("m", "", [Atom("O", 0, 0, 0), Atom("H", 1, 0, 0), Atom("Cl", 3, 0, 0)])
    interactions = [
        {"type": "hbond", "atoms": (0, 1), "distance": 1.8, "angle": 170.0, "intermolecular": True, "label": "O-H"},
        {"type": "short_contact", "atoms": (1, 2), "distance": 2.9, "intermolecular": False, "label": "H-Cl"},
    ]
    opts = ContactFilterOptions.from_strings(types="hbond", elements="O", min_distance=1.0, max_distance=2.0, require_intermolecular=True)
    filtered = filter_interactions(interactions, opts, mol)
    assert len(filtered) == 1
    assert filtered[0]["type"] == "hbond"
    summary = summarize_filtered_interactions(filtered)
    assert summary["counts_by_type"] == {"hbond": 1}
    csv = interactions_to_csv(filtered, mol)
    assert "hbond" in csv and "O" in csv
