from __future__ import annotations

from pathlib import Path

import pytest

from molecule_editor.core.gaussian_job_index import build_gaussian_job_index
from molecule_editor.core.gaussian_log import read_gaussian_log_all
from molecule_editor.core.property_tables import (
    charge_population_kinds,
    charge_table_from_molecule,
    select_charge_population,
)


def _gaussian_npa_log(*, include_mulliken: bool = True) -> str:
    mulliken = """
 Mulliken charges:
               1
      1  C   -0.120000
      2  H    0.120000
 Sum of Mulliken charges =   0.00000
""" if include_mulliken else ""
    return f""" Entering Gaussian System
 ----------------------------------------------------------------------
 #p b3lyp/6-31g(d) pop=(nbo) sp
 ----------------------------------------------------------------------
 NPA regression
 ----------------------------------------------------------------------
 Charge = 0 Multiplicity = 1
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          6           0        0.000000    0.000000    0.000000
      2          1           0        1.000000    0.000000    0.000000
 ---------------------------------------------------------------------
 SCF Done:  E(RB3LYP) =  -40.1234567890     A.U. after   8 cycles
{mulliken}
 Summary of Natural Population Analysis:

 Natural Population
 Natural    -----------------------------------------------
 Atom  No    Charge        Core      Valence    Rydberg      Total
 -----------------------------------------------------------------
 C      1   -0.503848      1.999320    4.487500    0.017028    6.503848
 H      2    0.503848      0.000000    0.493250    0.002902    0.496152
 =================================================================
 * Total *  0.000000      1.999320    4.980750    0.019930    7.000000

 Normal termination of Gaussian 16
"""


def test_1_2_40_job_index_parses_full_natural_population_table() -> None:
    lines = _gaussian_npa_log().splitlines()
    index = build_gaussian_job_index(
        lines,
        0,
        len(lines),
        route_text="#p b3lyp/6-31g(d) pop=(nbo) sp",
        optimization_row_names=(),
    )

    assert len(index.natural_population_tables) == 1
    records = index.natural_population_for(2)
    assert [row.symbol for row in records] == ["C", "H"]
    assert [row.atom_number for row in records] == [1, 2]
    assert [row.charge for row in records] == pytest.approx([-0.503848, 0.503848])
    assert [row.core for row in records] == pytest.approx([1.999320, 0.0])
    assert [row.valence for row in records] == pytest.approx([4.487500, 0.493250])
    assert [row.rydberg for row in records] == pytest.approx([0.017028, 0.002902])
    assert [row.total for row in records] == pytest.approx([6.503848, 0.496152])


def test_1_2_40_gaussian_reader_keeps_mulliken_and_npa_populations(tmp_path: Path) -> None:
    path = tmp_path / "npa.log"
    path.write_text(_gaussian_npa_log(), encoding="utf-8")

    mol = read_gaussian_log_all(str(path))[-1]

    assert mol.metadata["mulliken_charges"] == pytest.approx([-0.12, 0.12])
    assert mol.metadata["charge_populations"]["Mulliken"] == pytest.approx([-0.12, 0.12])
    assert mol.metadata["charge_populations"]["NPA"] == pytest.approx([-0.503848, 0.503848])
    assert mol.metadata["charge_population_kind"] == "Mulliken"
    assert mol.metadata["charge_population_label"] == "Mulliken charges"
    assert len(mol.metadata["natural_population_analysis"]) == 2
    assert mol.metadata["natural_population_analysis"][0]["core"] == pytest.approx(1.999320)


def test_1_2_40_charge_population_selection_switches_table_and_atom_charges(tmp_path: Path) -> None:
    path = tmp_path / "npa.log"
    path.write_text(_gaussian_npa_log(), encoding="utf-8")
    mol = read_gaussian_log_all(str(path))[-1]

    assert charge_population_kinds(mol) == ("Mulliken", "NPA")
    default_table = charge_table_from_molecule(mol)
    assert [row["charge"] for row in default_table.rows] == pytest.approx([-0.12, 0.12])
    assert {row["kind"] for row in default_table.rows} == {"Mulliken charges"}

    selected = select_charge_population(mol, "NPA")
    assert selected == pytest.approx([-0.503848, 0.503848])
    assert mol.metadata["charge_population_kind"] == "NPA"
    assert mol.metadata["charge_population_label"] == "NPA charges"
    assert [atom.charge for atom in mol.atoms] == pytest.approx([-0.503848, 0.503848])

    npa_table = charge_table_from_molecule(mol)
    assert [row["charge"] for row in npa_table.rows] == pytest.approx([-0.503848, 0.503848])
    assert {row["kind"] for row in npa_table.rows} == {"NPA charges"}


def test_1_2_40_npa_only_gaussian_is_still_available_as_atomic_charges(tmp_path: Path) -> None:
    path = tmp_path / "npa_only.log"
    path.write_text(_gaussian_npa_log(include_mulliken=False), encoding="utf-8")

    mol = read_gaussian_log_all(str(path))[-1]

    assert mol.metadata["mulliken_charges"] == []
    assert charge_population_kinds(mol) == ("NPA",)
    assert mol.metadata["charge_population_kind"] == "NPA"
    assert [row["charge"] for row in charge_table_from_molecule(mol).rows] == pytest.approx([-0.503848, 0.503848])


def test_1_2_40_npa_only_gaussian_is_exposed_by_stage5_analysis(tmp_path: Path) -> None:
    from molecule_editor.core.gaussian.parser import gaussian_analysis_from_molecules

    path = tmp_path / "npa_only.log"
    path.write_text(_gaussian_npa_log(include_mulliken=False), encoding="utf-8")
    molecules = read_gaussian_log_all(str(path))

    summary = gaussian_analysis_from_molecules(molecules)

    charge_tables = [table for table in summary.tables if table.title == "Atomic charges"]
    assert len(charge_tables) == 1
    assert [row["charge"] for row in charge_tables[0].rows] == pytest.approx([-0.503848, 0.503848])
