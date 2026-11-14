from __future__ import annotations

from pathlib import Path

import pytest

from molecule_editor.core.gaussian_log import GaussianLazyText, read_gaussian_log_all

BOHR_PER_ANGSTROM = 1.8897259886


def _lazy_fchk_text() -> str:
    coords_bohr = [0.0, 0.0, 0.0]
    coords = " ".join(f"{v:.10E}" for v in coords_bohr)
    coeffs = " ".join(str(float(i)) for i in range(1, 5))
    return f"""Carbon lazy fchk
# HF/STO-3G
Number of atoms                            I                1
Charge                                     I                0
Multiplicity                               I                1
Number of alpha electrons                  I                1
Number of beta electrons                   I                1
Number of basis functions                  I                2
Number of independent functions            I                2
Total Energy                               R       -3.700000000000E+01
Atomic numbers                             I   N=           1
 6
Current cartesian coordinates              R   N=           3
 {coords}
Shell types                                I   N=           1
 0
Number of primitives per shell             I   N=           1
 1
Shell to atom map                          I   N=           1
 1
Alpha Orbital Energies                     R   N=           2
 -1.0 0.5
Alpha MO coefficients                      R   N=           4
 {coeffs}
Total SCF Density                          R   N=           3
 1.0 0.0 1.0
"""


def test_fchk_heavy_arrays_are_deferred_until_requested(tmp_path: Path) -> None:
    path = tmp_path / "lazy.fchk"
    path.write_text(_lazy_fchk_text(), encoding="utf-8")

    pytest.importorskip("vtkmodules")
    from molecule_editor.core.fchk import FchkLazyFields, _parse_fchk_fields

    _title, _route, fields = _parse_fchk_fields(str(path), lazy_heavy_arrays=True)

    assert isinstance(fields, FchkLazyFields)
    assert fields.loaded_all is False
    assert "Alpha MO coefficients" in fields.deferred_labels
    assert fields.get("Number of atoms") == 1
    assert fields.loaded_all is False

    assert fields.get("Alpha MO coefficients") == [1.0, 2.0, 3.0, 4.0]
    assert fields.loaded_all is False
    assert "Total SCF Density" in fields.deferred_labels


def test_read_fchk_keeps_lazy_fields_in_metadata(tmp_path: Path) -> None:
    path = tmp_path / "lazy.fchk"
    path.write_text(_lazy_fchk_text(), encoding="utf-8")

    pytest.importorskip("vtkmodules")
    from molecule_editor.core.fchk import FchkLazyFields, read_fchk

    mol = read_fchk(str(path))
    fchk = mol.metadata["fchk"]

    assert fchk["lazy_fields_enabled"] is True
    assert "Alpha MO coefficients" in fchk["lazy_deferred_fields"]
    assert isinstance(fchk["fields"], FchkLazyFields)
    assert fchk["fields"].loaded_all is False
    assert len(mol.metadata["orbital_analysis"]["orbitals"]) == 2


def _minimal_gaussian_log() -> str:
    return """
 Entering Gaussian System
 #p hf/sto-3g opt

 ----------------------------------------------------------------------
 #p hf/sto-3g opt
 ----------------------------------------------------------------------
 Title Card Required
 ----------------------------------------------------------------------
 Charge = 0 Multiplicity = 1
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          6           0        0.000000    0.000000    0.000000
 ---------------------------------------------------------------------
 SCF Done:  E(RHF) =  -37.0000000000     A.U. after   8 cycles
 Item               Value     Threshold  Converged?
 Maximum Force      0.00001   0.00045    YES
 RMS     Force      0.00001   0.00030    YES
 Maximum Displacement 0.00002 0.00180    YES
 RMS     Displacement 0.00002 0.00120    YES
 Optimization completed.
 Normal termination of Gaussian
""".lstrip()


def test_gaussian_history_summaries_are_lazy(tmp_path: Path) -> None:
    path = tmp_path / "opt.log"
    path.write_text(_minimal_gaussian_log(), encoding="utf-8")

    mol = read_gaussian_log_all(str(path))[0]

    assert mol.metadata["lazy_gaussian_sections"] is True
    assert isinstance(mol.metadata["optimization_history_summary"], GaussianLazyText)
    assert isinstance(mol.metadata["gaussian_messages_summary"], GaussianLazyText)
    assert mol.metadata["optimization_history"] == []
    text = str(mol.metadata["optimization_history_summary"])
    assert "Optimization" in text
    assert "Maximum Force" in text


def test_cif_initial_display_marks_heavy_crystal_payloads_lazy(tmp_path: Path) -> None:
    path = tmp_path / "one.cif"
    path.write_text(
        """
data_one
_cell_length_a 10
_cell_length_b 10
_cell_length_c 10
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_space_group_name_H-M_alt 'P 1'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
C1 C 0.1 0.2 0.3
""".strip()
        + "\n",
        encoding="utf-8",
    )

    pytest.importorskip("vtkmodules")
    from molecule_editor.core.molecule_io import read_cif_all

    mol = read_cif_all(str(path))[0]

    assert mol.metadata["cif_lazy_payload"] == {"packing": True, "contacts": True, "void": True, "morphology": True, "publication": True, "source": "alpha_1.1.131"}
