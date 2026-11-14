from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.crystal.motif_search import search_crystal_motifs, motif_search_report


def _mol():
    atoms = [
        Atom("O", 0, 0, 0), Atom("H", 0, 0, 1), Atom("O", 0, 0, 2.7),
        Atom("O", 4, 0, 0), Atom("H", 4, 0, 1), Atom("O", 4, 0, 2.7),
    ]
    mol = Molecule("packing", "", atoms, [Bond(0, 1), Bond(3, 4)], metadata={"crystal_component_ids": [0, 0, 1, 2, 2, 3]})
    return mol


def test_search_crystal_motifs_groups_hbond_components():
    mol = _mol()
    interactions = [
        {"type": "hbond", "atoms": (0, 1, 2), "line": (1, 2), "intermolecular": True},
        {"type": "hbond", "atoms": (3, 4, 5), "line": (4, 5), "intermolecular": True},
    ]
    motifs = search_crystal_motifs(mol, interactions)
    assert any(m.kind == "hbond_chain" for m in motifs)
    text = motif_search_report(motifs)
    assert "Crystal motif search" in text
