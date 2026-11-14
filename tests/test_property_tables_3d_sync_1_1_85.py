from __future__ import annotations

from pathlib import Path

import pytest

from molecule_editor.core.models import Atom, Molecule


def _molecule_with_properties() -> Molecule:
    mol = Molecule(
        name="props",
        path="props.log",
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.2, 0.0, 0.0), Atom("H", -0.8, 0.0, 0.0)],
        metadata={
            "mulliken_charges": [0.25, -0.45, 0.20],
            "nmr_shieldings": [
                {"index": 1, "element": "C", "isotropic": 122.5, "anisotropy": 8.0},
                {"index": 2, "element": "O", "isotropic": 310.0, "anisotropy": 12.0},
            ],
            "dipole_moment_debye": {"x": 1.0, "y": 2.0, "z": 2.0, "magnitude": 3.0},
            "orbital_analysis": {
                "orbitals": [
                    {"index": 1, "energy_ev": -20.0, "occupation": 2.0, "spin": "alpha", "symmetry": "A"},
                    {"index": 2, "energy_ev": -10.0, "occupation": 2.0, "spin": "alpha", "symmetry": "A"},
                    {"index": 3, "energy_ev": 1.5, "occupation": 0.0, "spin": "alpha", "symmetry": "B"},
                ]
            },
        },
    )
    return mol


def test_1_1_85_property_tables_mark_homo_lumo_and_atom_indices() -> None:
    from molecule_editor.core.property_tables import (
        charge_table_from_molecule,
        nmr_table_from_molecule,
        orbital_energy_table_from_molecule,
        table_atom_index_for_row,
        table_orbital_index_for_row,
    )

    mol = _molecule_with_properties()
    mo_table = orbital_energy_table_from_molecule(mol)
    assert mo_table.title == "MO energy table"
    assert [row.get("frontier") for row in mo_table.rows] == ["", "HOMO", "LUMO"]
    assert table_orbital_index_for_row(mo_table, 1) == 2

    charge_table = charge_table_from_molecule(mol)
    assert charge_table.rows[1]["atom_index"] == 1
    assert charge_table.rows[1]["charge"] == pytest.approx(-0.45)
    assert table_atom_index_for_row(charge_table, 1) == 1

    nmr_table = nmr_table_from_molecule(mol)
    assert nmr_table.rows[0]["atom_index"] == 0
    assert nmr_table.rows[0]["isotropic"] == pytest.approx(122.5)
    assert table_atom_index_for_row(nmr_table, 0) == 0


def test_1_1_85_property_label_overlay_metadata_and_csv_export(tmp_path: Path) -> None:
    from molecule_editor.core.gaussian.frequencies import table_csv
    from molecule_editor.core.property_tables import (
        apply_property_labels_from_table,
        charge_table_from_molecule,
        dipole_vector_from_molecule,
        property_tables_export_bundle,
    )
    mol = _molecule_with_properties()
    table = charge_table_from_molecule(mol)
    applied = apply_property_labels_from_table(mol, table, value_key="charge", label="Mulliken charge")
    assert applied == 3
    assert mol.metadata["property_label_title"] == "Mulliken charge"
    assert mol.metadata["property_label_values"][0] == "0.25"

    csv_text = table_csv(table)
    assert "atom_index" in csv_text
    assert "-0.45" in csv_text

    bundle = property_tables_export_bundle(mol)
    assert "mo_energy_table.csv" in bundle
    assert "atomic_charges.csv" in bundle
    assert "nmr_shielding.csv" in bundle
    (tmp_path / "charges.csv").write_text(bundle["atomic_charges.csv"], encoding="utf-8")
    assert (tmp_path / "charges.csv").read_text(encoding="utf-8").startswith("index,")

    dipole = dipole_vector_from_molecule(mol)
    assert dipole is not None
    assert dipole.vector == pytest.approx((1.0, 2.0, 2.0))
    assert dipole.magnitude == pytest.approx(3.0)


def test_1_1_85_property_label_rendering_mode_when_vtk_is_available() -> None:
    pytest.importorskip("vtkmodules", reason="VTK label rendering is optional in lightweight CI")
    from molecule_editor.core.property_tables import apply_property_labels_from_table, charge_table_from_molecule
    from molecule_editor.rendering.labels import atom_label_text

    mol = _molecule_with_properties()
    apply_property_labels_from_table(mol, charge_table_from_molecule(mol), value_key="charge", label="Mulliken charge")
    assert atom_label_text(mol, 0, "property") == "0.25"


def test_1_1_85_table_widget_row_click_emits_atom_and_orbital_selection() -> None:
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from molecule_editor.core.property_tables import charge_table_from_molecule, orbital_energy_table_from_molecule
    from molecule_editor.gui.property_tables_dialog import PropertyTableWidget

    mol = _molecule_with_properties()
    selected_atoms: list[int] = []
    selected_orbitals: list[int] = []

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    charge_widget = PropertyTableWidget(charge_table_from_molecule(mol))
    charge_widget.atomSelected.connect(selected_atoms.append)
    charge_widget._emit_current_row_selection(1, 0)
    assert selected_atoms == [1]

    mo_widget = PropertyTableWidget(orbital_energy_table_from_molecule(mol))
    mo_widget.orbitalSelected.connect(selected_orbitals.append)
    mo_widget._emit_current_row_selection(2, 0)
    assert selected_orbitals == [3]
    charge_widget.close()
    mo_widget.close()
    app.processEvents()
