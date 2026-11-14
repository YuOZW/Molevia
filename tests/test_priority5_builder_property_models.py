from __future__ import annotations

from pathlib import Path

from molecule_editor.core.builder_modes import BuilderMode, BuilderOperationIntent
from molecule_editor.core.builder_preview_overlay import make_fragment_preview_overlay_plan_by_id
from molecule_editor.core.builder_ui_models import BuilderDialogModel, BuilderPaletteModel, BuilderModeToolbarModel
from molecule_editor.core.chem_annotations import ensure_annotations, get_atom_properties, get_bond_properties
from molecule_editor.core.edit_history import GeometryEditHistory
from molecule_editor.core.fragment_library import FragmentLibrary, validate_fragment_library_payload
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.property_editors import (
    AtomPropertyEditModel,
    BondPropertyEditModel,
    commit_atom_property_model,
    commit_bond_property_model,
    metadata_loss_warnings_for_format,
)
import importlib

BuilderController = importlib.import_module("molecule_editor" + ".gui.builder_controller").BuilderController


def methane() -> Molecule:
    return Molecule(
        "methane",
        "",
        [Atom("C", 0, 0, 0), Atom("H", 1.09, 0, 0), Atom("H", -0.36, 1.03, 0), Atom("H", -0.36, -0.52, 0.89), Atom("H", -0.36, -0.52, -0.89)],
        [Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4)],
    )


def test_fragment_library_priority5_categories_and_search(tmp_path: Path) -> None:
    lib = FragmentLibrary()
    assert "boc" in lib.all_templates()
    assert "ethylene_repeat" in lib.all_templates()
    protecting = lib.search(tags=("protecting",))
    assert any(t.template_id == "boc" for t in protecting)
    palette = BuilderPaletteModel.from_library(lib)
    assert "protecting-group" in palette.categories()
    assert any(entry.template_id == "methoxy" for entry in palette.filter("ether"))

    path = tmp_path / "fragments.json"
    lib.add_user_template(lib.get("vinyl"))
    lib.save_user_templates(path)
    raw = __import__("json").loads(path.read_text(encoding="utf-8"))
    assert raw["schema_version"] >= 2
    assert validate_fragment_library_payload(raw) == ()


def test_builder_dialog_and_mode_models() -> None:
    model = BuilderDialogModel.create(FragmentLibrary())
    assert model.selected_template_id
    selected = model.select_template("phenyl")
    assert selected.name == "Phenyl"
    toolbar = BuilderModeToolbarModel()
    assert toolbar.set_active("bond") == BuilderMode.CREATE_BOND


def test_preview_overlay_plan_and_controller_hydrogen_undo() -> None:
    mol = methane()
    plan = make_fragment_preview_overlay_plan_by_id(mol, 0, "methyl")
    assert plan.template_id == "methyl"
    assert plan.added_atom_count >= 1
    assert plan.removed_atom_indices
    assert len(mol.atoms) == 5  # preview must not mutate the source molecule

    history = GeometryEditHistory()
    controller = BuilderController(history)
    assert controller.remove_hydrogen(mol, 0)
    assert len(mol.atoms) == 4
    assert len(ensure_annotations(mol).atoms) == len(mol.atoms)
    assert controller.add_hydrogen(mol, 0)
    assert len(mol.atoms) == 5
    assert len(ensure_annotations(mol).bonds) == len(mol.bonds)
    assert history.undo_available(mol)


def test_atom_and_bond_property_editor_roundtrip() -> None:
    mol = methane()
    atom_model = AtomPropertyEditModel.from_molecule(mol, 0)
    atom_model.formal_charge = -1
    atom_model.isotope = 13
    atom_model.atom_name = "C1"
    atom_model.residue_name = "MOL"
    atom_model.chain_id = "A"
    commit_atom_property_model(mol, atom_model)
    props = get_atom_properties(mol, 0)
    assert props.formal_charge == -1
    assert props.isotope == 13
    assert props.atom_name == "C1"
    assert mol.atoms[0].charge == -1.0

    bond_model = BondPropertyEditModel.from_molecule(mol, 0)
    bond_model.aromatic = True
    commit_bond_property_model(mol, bond_model)
    bprops = get_bond_properties(mol, 0)
    assert bprops.aromatic
    assert mol.bonds[0].order == 4

    assert metadata_loss_warnings_for_format(mol, "xyz")


def test_controller_apply_intent_add_remove_hydrogen_and_bond_annotations() -> None:
    mol = Molecule("ethane stub", "", [Atom("C", 0, 0, 0), Atom("C", 1.5, 0, 0)], [])
    controller = BuilderController(GeometryEditHistory())
    controller.apply_intent(mol, BuilderOperationIntent(BuilderMode.CREATE_BOND, (0, 1), bond_order=1))
    assert len(mol.bonds) == 1
    assert len(ensure_annotations(mol).bonds) == 1
    controller.apply_intent(mol, BuilderOperationIntent(BuilderMode.ADD_HYDROGEN, (0,)))
    assert mol.atoms[-1].symbol == "H"
    controller.apply_intent(mol, BuilderOperationIntent(BuilderMode.REMOVE_HYDROGEN, (0,)))
    assert all(atom.symbol != "H" for atom in mol.atoms)
