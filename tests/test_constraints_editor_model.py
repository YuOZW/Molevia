from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.constraints_editor import ConstraintsEditorModel


def test_constraints_editor_model_adds_freeze_and_scan() -> None:
    mol = Molecule("x", "", [Atom("C", 0, 0, 0), Atom("H", 1, 0, 0), Atom("H", 1, 1, 0)])
    model = ConstraintsEditorModel(mol)
    model.add_from_selection((0, 1), action="freeze")
    model.add_from_selection((0, 1, 2), action="scan", steps=6, step_size=3.0)
    assert model.as_text().splitlines() == ["B 1 2 F", "A 1 2 3 S 6 3"]
    assert "Bond" in model.summaries()[0]


def test_constraints_editor_model_loads_existing_text() -> None:
    model = ConstraintsEditorModel()
    model.load_text("D 1 2 3 4 F\n")
    assert model.as_text() == "D 1 2 3 4 F"
