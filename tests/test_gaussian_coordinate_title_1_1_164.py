from __future__ import annotations

from pathlib import Path

import pytest

from molecule_editor.core.gaussian_log import read_gaussian_log_all


def _opt_log_text() -> str:
    return """
 Entering Link 1 = C:\\G16\\l1.exe PID=123
 ----------------------------------------------------------------------
 #p b3lyp/6-31g(d) opt
 ----------------------------------------------------------------------
 Long user title that should not become the XYZ comment line
 ----------------------------------------------------------------------
 Charge = 0 Multiplicity = 1
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          8           0        0.000000    0.000000    0.000000
      2          1           0        0.957200    0.000000    0.000000
 ---------------------------------------------------------------------
 SCF Done:  E(RB3LYP) =  -4899.3953552600     A.U. after   8 cycles
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          8           0        0.010000    0.000000    0.000000
      2          1           0        0.960000    0.000000    0.000000
 ---------------------------------------------------------------------
 SCF Done:  E(RB3LYP) =  -4899.4000000000     A.U. after   7 cycles
 Normal termination of Gaussian
""".lstrip()


def _opt_log_without_energy_text() -> str:
    return """
 Entering Link 1 = C:\\G16\\l1.exe PID=123
 ----------------------------------------------------------------------
 #p hf/sto-3g opt
 ----------------------------------------------------------------------
 No energy opt
 ----------------------------------------------------------------------
 Charge = 0 Multiplicity = 1
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          1           0        0.000000    0.000000    0.000000
 ---------------------------------------------------------------------
 Normal termination of Gaussian
""".lstrip()


def test_gaussian_optimization_coordinate_title_uses_short_opt_energy_label(tmp_path: Path) -> None:
    path = tmp_path / "opt.log"
    path.write_text(_opt_log_text(), encoding="utf-8")

    mols = read_gaussian_log_all(str(path))

    assert [mol.metadata["coordinate_title"] for mol in mols] == [
        "Opt.1: E=-4899.3953552600",
        "Opt.2: E=-4899.4000000000",
    ]
    assert mols[0].metadata["display_title"] == "Opt.1: E=-4899.3953552600"
    assert mols[0].metadata["job_title"] == "Long user title that should not become the XYZ comment line"
    assert mols[0].comment == "Long user title that should not become the XYZ comment line"


def test_gaussian_coordinate_title_without_energy_stays_short(tmp_path: Path) -> None:
    path = tmp_path / "opt_no_energy.log"
    path.write_text(_opt_log_without_energy_text(), encoding="utf-8")

    mol = read_gaussian_log_all(str(path))[0]

    assert mol.metadata["coordinate_title"] == "Opt.1"
    assert "\n" not in mol.metadata["coordinate_title"]
