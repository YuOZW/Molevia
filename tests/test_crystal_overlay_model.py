from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.crystal_overlay_viewer import build_crystal_overlay_plan


def test_crystal_overlay_plan_contains_overlay_molecule():
    ref = Molecule("a", "", [Atom("C", 0, 0, 0), Atom("O", 1, 0, 0), Atom("N", 0, 1, 0)])
    mob = Molecule("b", "", [Atom("C", 2, 2, 0), Atom("O", 3, 2, 0), Atom("N", 2, 3, 0)])
    plan = build_crystal_overlay_plan(ref, mob)
    assert plan.overlay_molecule is not None
    assert plan.result.matched_atoms == 3
    assert "Packing similarity" in plan.report
