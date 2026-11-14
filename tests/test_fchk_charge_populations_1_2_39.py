from __future__ import annotations

from pathlib import Path

import pytest


def _post_mo_charge_fchk_text() -> str:
    """Minimal FCHK matching real Gaussian ordering seen in user files.

    The charge arrays deliberately appear after Alpha MO coefficients so the
    geometry-first pass must stop before seeing them.
    """

    return """Post-MO charges FCHK
#p wb97xd/6-31g(d) pop=npa
Number of atoms                            I                2
Charge                                     I                0
Multiplicity                               I                1
Number of alpha electrons                  I                5
Number of beta electrons                   I                5
Number of basis functions                  I                4
Number of independent functions            I                4
Total Energy                               R       -7.500000000000E+01
Atomic numbers                             I   N=           2
 6 8
Current cartesian coordinates              R   N=           6
 0.000000 0.000000 0.000000 2.200000 0.000000 0.000000
Alpha Orbital Energies                     R   N=           4
 -1.000000 -0.500000 0.100000 0.500000
Alpha MO coefficients                      R   N=          16
 1 2 3 4 5 6 7 8
 9 10 11 12 13 14 15 16
Total SCF Density                          R   N=          10
 1 0 1 0 1 0 1 0 1 0
Mulliken Charges                           R   N=           2
 -0.125000 0.125000
NPA Charges                                R   N=           2
 -0.500000 0.500000
ESP Charges                                R   N=           2
 -0.200000 0.200000
APT Charges                                R   N=           2
 -0.300000 0.300000
"""


def test_1_2_39_initial_fchk_read_keeps_post_mo_charges_deferred(tmp_path: Path) -> None:
    path = tmp_path / "post_mo_charges.fchk"
    path.write_text(_post_mo_charge_fchk_text(), encoding="utf-8")

    from molecule_editor.core.fchk import FchkLazyFields, read_fchk

    mol = read_fchk(str(path))
    fchk = mol.metadata["fchk"]
    fields = fchk["fields"]

    assert isinstance(fields, FchkLazyFields)
    assert fields.full_index_pending is True
    assert fields.full_index_build_count == 0
    assert fchk["charge_populations_pending"] is True
    assert fchk["charge_populations_resolved"] is False
    assert fchk["charge_populations"] == {}
    assert fchk["atomic_charges"] == []
    assert mol.metadata["mulliken_charges"] == []
    assert [atom.charge for atom in mol.atoms] == pytest.approx([0.0, 0.0])


def test_1_2_39_resolve_charge_populations_loads_only_small_charge_arrays(tmp_path: Path) -> None:
    path = tmp_path / "post_mo_charges.fchk"
    path.write_text(_post_mo_charge_fchk_text(), encoding="utf-8")

    from molecule_editor.core.fchk import FchkLazyFields, read_fchk, resolve_fchk_charge_populations

    mol = read_fchk(str(path))
    fchk = mol.metadata["fchk"]
    fields = fchk["fields"]
    assert isinstance(fields, FchkLazyFields)

    populations = resolve_fchk_charge_populations(mol)

    assert populations == {
        "Mulliken": [-0.125, 0.125],
        "ESP": [-0.2, 0.2],
        "APT": [-0.3, 0.3],
        "NPA": [-0.5, 0.5],
    }
    assert fields.full_index_build_count == 1
    assert fields.full_index_ready is True
    assert fields.loaded_all is False
    assert "Alpha MO coefficients" in fields.deferred_labels
    assert "Total SCF Density" in fields.deferred_labels
    assert "Mulliken Charges" not in fields.deferred_labels
    assert "NPA Charges" not in fields.deferred_labels

    assert fchk["charge_populations_pending"] is False
    assert fchk["charge_populations_resolved"] is True
    assert fchk["charge_population_label"] == "Mulliken charges"
    assert fchk["atomic_charges"] == pytest.approx([-0.125, 0.125])
    assert mol.metadata["charge_populations"] == populations
    assert mol.metadata["mulliken_charges"] == pytest.approx([-0.125, 0.125])
    assert [atom.charge for atom in mol.atoms] == pytest.approx([-0.125, 0.125])

    # A second request must reuse the resolved metadata and not rebuild/reload.
    assert resolve_fchk_charge_populations(mol) == populations
    assert fields.full_index_build_count == 1


def test_1_2_39_property_table_request_resolves_post_mo_fchk_charges(tmp_path: Path) -> None:
    path = tmp_path / "post_mo_charges.fchk"
    path.write_text(_post_mo_charge_fchk_text(), encoding="utf-8")

    from molecule_editor.core.fchk import read_fchk
    from molecule_editor.core.property_tables import charge_table_from_molecule

    mol = read_fchk(str(path))
    assert mol.metadata["fchk"]["fchk_full_index_pending"] is True

    table = charge_table_from_molecule(mol)

    assert [row["charge"] for row in table.rows] == pytest.approx([-0.125, 0.125])
    assert {row["kind"] for row in table.rows} == {"Mulliken charges"}
    assert mol.metadata["fchk"]["charge_populations"]["NPA"] == pytest.approx([-0.5, 0.5])
    assert mol.metadata["fchk"]["fchk_full_index_build_count"] == 1
