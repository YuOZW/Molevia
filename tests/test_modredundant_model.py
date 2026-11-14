from molecule_editor.core.modredundant import ModRedundantEntry, ModRedundantAction, entries_from_text, entry_from_selection, human_summary
from molecule_editor.core.models import Atom, Molecule


def test_freeze_and_scan_lines_use_gaussian_one_based_indices() -> None:
    assert ModRedundantEntry.freeze((0, 1)).to_gaussian_line() == "B 1 2 F"
    assert ModRedundantEntry.scan((0, 1, 2, 3), steps=12, step_size=5.0).to_gaussian_line() == "D 1 2 3 4 S 12 5"


def test_parse_roundtrip() -> None:
    lines = "B 1 2 F\nA 1 2 3 S 10 2.5\nnot a modred line"
    entries = entries_from_text(lines)
    assert [e.to_gaussian_line() for e in entries] == ["B 1 2 F", "A 1 2 3 S 10 2.5"]


def test_entry_from_selection_infers_coordinate_kind() -> None:
    assert entry_from_selection((2, 3, 4), action=ModRedundantAction.FREEZE).kind.value == "A"


def test_summary_can_include_measured_value() -> None:
    mol = Molecule("h2", "", [Atom("H", 0, 0, 0), Atom("H", 0, 0, 0.74)])
    text = human_summary(ModRedundantEntry.freeze((0, 1)), mol)
    assert "0.7400" in text
