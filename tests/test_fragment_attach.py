from molecule_editor.core.edit_history import GeometryEditHistory, make_snapshot, restore_snapshot_data
from molecule_editor.core.fragment_attach import FragmentAttachOptions, attach_fragment_to_atom, attach_fragment_with_history
from molecule_editor.core.fragment_templates import builtin_fragment_templates, fragment_template_from_mapping, fragment_template_from_molecule
from molecule_editor.core.models import Atom, Bond, Molecule


def _methane() -> Molecule:
    return Molecule(
        "methane",
        "",
        [
            Atom("C", 0.0, 0.0, 0.0),
            Atom("H", 1.09, 0.0, 0.0),
            Atom("H", -0.36, 1.03, 0.0),
            Atom("H", -0.36, -0.52, 0.89),
            Atom("H", -0.36, -0.52, -0.89),
        ],
        [Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4)],
    )


def test_builtin_methyl_template_attaches_with_target_h_replacement() -> None:
    mol = _methane()
    template = builtin_fragment_templates()["methyl"]

    result = attach_fragment_to_atom(mol, 0, template)

    assert result.changed is True
    assert len(mol.atoms) == 8  # CH4 - H + CH3
    assert len(mol.bonds) == 7
    assert mol.modified is True
    assert any(bond.i == 0 or bond.j == 0 for bond in mol.bonds)


def test_attach_fragment_with_history_pushes_exactly_one_undo_snapshot() -> None:
    mol = _methane()
    history = GeometryEditHistory()
    before = make_snapshot(mol)

    result = attach_fragment_with_history(mol, 0, builtin_fragment_templates()["hydroxy"], history)

    assert result.changed is True
    assert len(history.undo[id(mol)]) == 1
    assert history.undo[id(mol)][0] == before

    restore_snapshot_data(mol, history.pop_undo(mol))
    assert make_snapshot(mol) == before


def test_fragment_template_schema_roundtrips_from_mapping_and_molecule() -> None:
    template = fragment_template_from_mapping(
        {
            "id": "chloride",
            "name": "Chloride",
            "anchor_atom_index": 0,
            "atoms": [{"symbol": "Cl", "x": 0.0, "y": 0.0, "z": 0.0}],
            "bonds": [],
        }
    )
    mol = template.to_molecule()
    rebuilt = fragment_template_from_molecule(mol, template_id="rebuilt", anchor_atom_index=0)

    assert template.name == "Chloride"
    assert rebuilt.atoms[0].symbol == "Cl"


def test_attach_fragment_without_removing_target_hydrogen_adds_substituent() -> None:
    mol = Molecule("carbon", "", [Atom("C", 0.0, 0.0, 0.0)], [])
    template = builtin_fragment_templates()["hydroxy"]

    result = attach_fragment_to_atom(mol, 0, template, FragmentAttachOptions(replace_target_hydrogen=False))

    assert result.changed is True
    assert len(mol.atoms) == 2  # target carbon + O; template leaving H removed
    assert len(mol.bonds) == 1
