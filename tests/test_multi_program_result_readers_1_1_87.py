from __future__ import annotations

from pathlib import Path

from molecule_editor.core.calculation_results import (
    CalculationEnergy,
    CalculationReaderDiagnostic,
    CalculationResults,
)
from molecule_editor.core.cp2k_output import is_cp2k_output, read_cp2k_output, read_cp2k_output_all
from molecule_editor.core.molecule_io import read_structure_file
from molecule_editor.core.orca_log import read_orca_results
from molecule_editor.core.program_capabilities import ProgramSupportLevel
from molecule_editor.core.program_registry import get_program, program_for_path
from molecule_editor.core.qchem_output import is_qchem_output, read_qchem_output, read_qchem_output_all
from molecule_editor.core.xtb_results import read_xtb_results


ORCA_WITH_ORBITALS = """
                         O   R   C   A
Program Version 5.0.0
Total Charge           Charge       0
Multiplicity           Mult         1
CARTESIAN COORDINATES (ANGSTROEM)
---------------------------------
O      0.000000     0.000000     0.000000
H      0.000000     0.000000     0.960000
H      0.920000     0.000000    -0.240000
---------------------------------
FINAL SINGLE POINT ENERGY     -76.123456789
ORBITAL ENERGIES
----------------
  NO   OCC          E(Eh)            E(eV)
   0   2.0000     -20.000000      -544.2277
   1   2.0000      -0.500000       -13.6057
   2   0.0000       0.100000         2.7211
MULLIKEN ATOMIC CHARGES
-----------------------
   0 O : -0.800000
   1 H :  0.400000
   2 H :  0.400000
ORCA TERMINATED NORMALLY
"""


QCHEM_TEXT = """
Q-Chem 6.1
$molecule
0 1
O 0.000000 0.000000 0.000000
H 0.000000 0.000000 0.960000
H 0.920000 0.000000 -0.240000
$end
SCF   energy in the final basis set = -76.0123456789
Total energy in the final basis set = -76.1123456789
VIBRATIONAL ANALYSIS
 Frequency: 1595.0 3657.0 3756.0
Mulliken Net Atomic Charges
 1 O -0.8
 2 H 0.4
 3 H 0.4
Thank you very much for using Q-Chem.
"""


CP2K_TEXT = """
 CP2K| version string: CP2K version 2024.1
 MODULE QUICKSTEP
 &COORD
 O 0.000000 0.000000 0.000000
 H 0.000000 0.000000 0.960000
 H 0.920000 0.000000 -0.240000
 &END COORD
 ENERGY| Total FORCE_EVAL ( QS ) energy (a.u.):              -76.2123456789
 Mulliken Population Analysis
 #  Atom  Element  Charge
 1  1 O -0.7
 2  2 H 0.35
 3  3 H 0.35
 PROGRAM ENDED AT
"""


def test_1_1_87_calculation_results_metadata_includes_reader_diagnostics() -> None:
    result = CalculationResults(
        program="Demo",
        source_path="demo.out",
        energies=(CalculationEnergy(1, -1.0, "demo"),),
        diagnostics=(CalculationReaderDiagnostic("warning", "demo.partial", "partial parse", section="Demo"),),
    )
    metadata = result.to_metadata()["calculation_result"]
    assert metadata["diagnostics"][0]["code"] == "demo.partial"
    assert "partial parse" in result.summary_text()


def test_1_1_87_orca_reader_exposes_program_neutral_result_and_orbitals(tmp_path: Path) -> None:
    path = tmp_path / "orca.out"
    path.write_text(ORCA_WITH_ORBITALS, encoding="utf-8")
    result = read_orca_results(path)
    assert result.program_id == "orca"
    assert len(result.structures) == 1
    assert result.energies[-1].energy_hartree == -76.123456789
    assert [orb.occupation for orb in result.orbitals] == [2.0, 2.0, 0.0]
    mol = read_structure_file(str(path))[0]
    assert mol.metadata["calculation_result"]["orbital_count"] == 3
    assert mol.metadata["calculation_reader_diagnostics"] == []


def test_1_1_87_qchem_reader_foundation_and_registry(tmp_path: Path) -> None:
    path = tmp_path / "qchem.out"
    path.write_text(QCHEM_TEXT, encoding="utf-8")
    assert is_qchem_output(path)
    result = read_qchem_output(path)
    assert result.program_id == "qchem"
    assert len(result.structures[0].atoms) == 3
    assert result.energies[-1].energy_hartree == -76.1123456789
    assert len(result.frequencies) == 3
    assert len(result.charges) == 3
    mol = read_qchem_output_all(path)[0]
    assert mol.metadata["program_id"] == "qchem"
    cap = get_program("qchem")
    assert cap is not None
    assert cap.can_read_results is True
    assert cap.support_level == ProgramSupportLevel.MAINTENANCE_ONLY
    assert "qchem" in {candidate.program_id for candidate in program_for_path(path)}


def test_qchem_sniffer_does_not_claim_gaussian_checkpoint_path(tmp_path: Path) -> None:
    path = tmp_path / "gaussian.log"
    path.write_text(
        """ Entering Gaussian System, Link 0=g16
 Output=/scratch/qchem.out
 #p hf/sto-3g sp

 Single point

 Charge = 0 Multiplicity = 1
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          8           0        0.000000    0.000000    0.000000
 ---------------------------------------------------------------------
 SCF Done:  E(RHF) =  -74.00000000     A.U. after   8 cycles
 Normal termination of Gaussian 16
""",
        encoding="utf-8",
    )

    assert not is_qchem_output(path)
    molecule = read_structure_file(str(path))[0]
    assert molecule.source_format == "gaussian_log"
    assert len(molecule.atoms) == 1


def test_1_1_87_cp2k_reader_foundation_and_registry(tmp_path: Path) -> None:
    path = tmp_path / "cp2k.out"
    path.write_text(CP2K_TEXT, encoding="utf-8")
    assert is_cp2k_output(path)
    result = read_cp2k_output(path)
    assert result.program_id == "cp2k"
    assert len(result.structures[0].atoms) == 3
    assert result.energies[-1].energy_hartree == -76.2123456789
    assert len(result.charges) == 3
    mol = read_cp2k_output_all(path)[0]
    assert mol.metadata["program_id"] == "cp2k"
    cap = get_program("cp2k")
    assert cap is not None
    assert cap.can_read_results is True
    assert cap.supports_periodic is True
    assert "cp2k" in {candidate.program_id for candidate in program_for_path(path)}


def test_1_1_87_xtb_reader_reports_partial_text_diagnostics_when_structure_missing(tmp_path: Path) -> None:
    path = tmp_path / "xtb.log"
    path.write_text("xtb GFN2-xTB\n| TOTAL ENERGY -5.0\nmolecular dipole\n 0.0 0.0 1.0\n", encoding="utf-8")
    result = read_xtb_results(path)
    assert result.structures[0].atoms == []
    assert any(diag.code == "xtb.structure.missing" for diag in result.diagnostics)
