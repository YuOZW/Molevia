from molecule_editor.core.builder_modes import BuilderMode, intent_from_selection
from molecule_editor.core.edit_history import GeometryEditHistory
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.builder_controller import BuilderController


def test_builder_intent_validation() -> None:
    intent = intent_from_selection("bond", (0, 1), bond_order=2)
    assert intent.mode == BuilderMode.CREATE_BOND


def test_builder_controller_change_element_and_bond_push_one_undo() -> None:
    mol = Molecule("m", "", [Atom("C", 0, 0, 0), Atom("H", 1, 0, 0)])
    history = GeometryEditHistory()
    controller = BuilderController(history)
    assert controller.change_element(mol, 0, "N")
    assert mol.atoms[0].symbol == "N"
    assert len(history.undo[id(mol)]) == 1
    assert controller.create_or_update_bond(mol, 0, 1, 2)
    assert mol.bonds[0].order == 2
    assert len(history.undo[id(mol)]) == 2


def test_builder_controller_attach_from_library() -> None:
    mol = Molecule("m", "", [Atom("C", 0, 0, 0), Atom("H", 1.09, 0, 0)], bonds=[])
    # add target C-H bond so terminal-H replacement can be planned
    controller = BuilderController(GeometryEditHistory())
    controller.create_or_update_bond(mol, 0, 1, 1)
    result = controller.attach_fragment_by_id(mol, 0, "methyl")
    assert result.changed
    assert any(atom.symbol == "C" for atom in mol.atoms[1:])


def test_builder_controller_preview_reports_counts() -> None:
    mol = Molecule("m", "", [Atom("C", 0, 0, 0), Atom("H", 1.09, 0, 0)], bonds=[])
    controller = BuilderController(GeometryEditHistory())
    preview = controller.preview_fragment(mol, 0, "phenyl")
    assert preview.template_id == "phenyl"
    assert preview.added_atom_count >= 6
