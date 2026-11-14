from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.crystal.packing_similarity import compare_packing_similarity, packing_similarity_report, contact_signature_difference


def test_packing_similarity_matches_translated_shells():
    ref = Molecule("ref", "", [Atom("C", 0, 0, 0), Atom("O", 1, 0, 0), Atom("N", 0, 1, 0), Atom("H", 0, 0, 1)], [Bond(0, 1), Bond(0, 2)])
    mob = Molecule("mob", "", [Atom("C", 5, 5, 0), Atom("O", 6, 5, 0), Atom("N", 5, 6, 0), Atom("H", 5, 5, 1)], [Bond(0, 1), Bond(0, 2)])
    result = compare_packing_similarity(ref, mob)
    assert result.matched_atoms == 3
    assert result.rmsd is not None and result.rmsd < 1e-6
    assert "Packing similarity" in packing_similarity_report(result)


def test_contact_signature_difference_reports_mobile_minus_reference():
    diff = contact_signature_difference([{"type": "hbond"}], [{"type": "hbond"}, {"type": "pi_pi"}])
    assert diff["hbond"] == 0
    assert diff["pi_pi"] == 1
