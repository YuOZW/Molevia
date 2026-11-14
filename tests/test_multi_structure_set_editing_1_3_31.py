from __future__ import annotations

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.structure_sets import StructureSet, clone_as_editable_structure_set, structure_set_to_xyz_text
from tests.test_tree_summary_lazy_1_1_103 import qapp  # noqa: F401


def _molecule(name: str, x: float) -> Molecule:
    return Molecule(
        name=name,
        path="",
        comment=f"comment {name}",
        atoms=[Atom("H", x, 0.0, 0.0)],
        source_format="xyz",
        read_only=True,
    )


def test_structure_set_xyz_text_preserves_frame_order_and_comments() -> None:
    first = _molecule("first", 0.0)
    second = _molecule("second", 1.0)

    text = structure_set_to_xyz_text([first, second])

    lines = text.splitlines()
    assert lines[::3] == ["1", "1"]
    assert lines[1::3] == ["comment first", "comment second"]
    assert lines[2].split()[0] == "H"
    assert float(lines[5].split()[1]) == 1.0


def test_editable_structure_set_clone_is_independent_and_editable() -> None:
    source = StructureSet("source.xyz", [_molecule("first", 0.0), _molecule("second", 1.0)], source_path="source.xyz")

    clone = clone_as_editable_structure_set(source)

    assert clone.editable is True
    assert clone.source_set_id == source.set_id
    assert len(clone.molecules) == 2
    assert all(molecule.read_only is False for molecule in clone.molecules)
    clone.molecules[0].atoms[0].x = 9.0
    assert source.molecules[0].atoms[0].x == 0.0


def test_editable_structure_set_membership_can_change_without_source_mutation() -> None:
    source = StructureSet("source.xyz", [_molecule("first", 0.0), _molecule("second", 1.0)])
    clone = clone_as_editable_structure_set(source)
    clone.molecules.pop(0)
    clone.molecules.append(_molecule("third", 2.0))

    assert [molecule.name for molecule in source.molecules] == ["first", "second"]
    assert [molecule.name for molecule in clone.molecules] == ["second - 編集用.xyz", "third"]


def test_coordinate_tab_all_structures_mode_is_limited_to_the_file_root(qapp) -> None:  # noqa: ANN001
    from molecule_editor.gui.main_window import MainWindow

    window = MainWindow()
    try:
        first = _molecule("first", 0.0)
        second = _molecule("second", 1.0)
        window._add_file_group("multi.xyz", [first, second], activate=True)
        root = window.tree.topLevelItem(0)
        window.tabs.setCurrentIndex(1)
        window.refresh_coordinate_text()

        control = window.coordinate_all_structures_check
        assert control.isEnabled()
        control.setChecked(True)
        assert window.coordinate_editor.isReadOnly()
        assert window.coordinate_editor.toPlainText().splitlines()[::3] == ["1", "1"]

        window.tree.setCurrentItem(root.child(0))
        window.refresh_coordinate_text()
        assert not control.isEnabled()
        assert window.coordinate_editor.toPlainText().splitlines()[1] == "comment first"
    finally:
        window.close()


def test_editable_set_tree_supports_add_and_delete(qapp, monkeypatch) -> None:  # noqa: ANN001
    from PySide6 import QtWidgets
    from molecule_editor.gui.main_window import MainWindow

    window = MainWindow()
    try:
        window._add_file_group("multi.xyz", [_molecule("first", 0.0), _molecule("second", 1.0)], activate=False)
        source = window._structure_set_for_tree_item(window.tree.topLevelItem(0))
        editable = window.create_editable_copy_from_structure_set(source)
        root = window.tree.topLevelItem(1)
        assert root.childCount() == 2

        editable.molecules.append(clone_as_editable_structure_set(StructureSet("extra", [_molecule("third", 2.0)])).molecules[0])
        window._refresh_editable_structure_set_tree(editable)
        assert root.childCount() == 3

        monkeypatch.setattr(
            QtWidgets.QMessageBox,
            "question",
            staticmethod(lambda *args, **kwargs: QtWidgets.QMessageBox.StandardButton.Yes),
        )
        window._remove_structure_set_member(editable, editable.molecules[1])
        assert root.childCount() == 2
        assert len(editable.molecules) == 2
    finally:
        window.close()
