from molecule_editor.core.models import Atom, Molecule
from molecule_editor.crystal.packing_comparison import compare_packing_shells, packing_comparison_text


def test_compare_packing_shells_identical_rmsd_zero():
    atoms = [Atom("C", 0, 0, 0), Atom("C", 1, 0, 0), Atom("O", 0, 1, 0), Atom("N", 0, 0, 1)]
    a = Molecule("a", "", atoms)
    b = Molecule("b", "", [Atom(x.symbol, x.x + 2, x.y, x.z) for x in atoms])
    result = compare_packing_shells(a, b)
    assert result.matched_atoms == 4
    assert result.rmsd is not None and result.rmsd < 1e-8
    assert "RMSD" in packing_comparison_text(result)
