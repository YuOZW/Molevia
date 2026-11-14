from __future__ import annotations

from pathlib import Path

import pytest

from tests.test_fchk_lazy_field_subset_1_1_122 import _subset_fchk_text


def test_orbital_coefficients_use_mo_slice_without_loading_density_or_beta(tmp_path: Path) -> None:
    path = tmp_path / "subset.fchk"
    path.write_text(_subset_fchk_text(), encoding="utf-8")

    pytest.importorskip("vtkmodules")
    from molecule_editor.core.fchk import FchkLazyFields, read_fchk
    from molecule_editor.core.gto_basis import build_gto_basis_from_fchk, orbital_coefficients_from_fchk

    mol = read_fchk(str(path))
    fchk = mol.metadata["fchk"]
    fields = fchk["fields"]
    assert isinstance(fields, FchkLazyFields)
    assert fields.loaded_all is False

    basis = build_gto_basis_from_fchk(mol)
    assert basis.n_functions == 2
    assert fields.loaded_all is False
    assert "Alpha MO coefficients" in fields.deferred_labels
    assert "Beta MO coefficients" in fields.deferred_labels
    assert "Total SCF Density" in fields.deferred_labels

    orbital = fchk["orbitals"][1]
    coeff = orbital_coefficients_from_fchk(mol, orbital, basis)

    assert coeff.coefficients.tolist() == [3.0, 4.0]
    assert fields.loaded_all is False
    assert "Alpha MO coefficients" in fields.deferred_labels
    assert "Beta MO coefficients" in fields.deferred_labels
    assert "Total SCF Density" in fields.deferred_labels
