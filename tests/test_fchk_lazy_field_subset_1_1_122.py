from __future__ import annotations

from pathlib import Path

import pytest


def _subset_fchk_text() -> str:
    return """Hydrogen subset fchk
# HF/STO-3G
Number of atoms                            I                1
Charge                                     I                0
Multiplicity                               I                1
Number of alpha electrons                  I                1
Number of beta electrons                   I                0
Number of basis functions                  I                2
Number of independent functions            I                2
Total Energy                               R       -5.000000000000E-01
Atomic numbers                             I   N=           1
 1
Current cartesian coordinates              R   N=           3
 0.0000000000E+00 0.0000000000E+00 0.0000000000E+00
Shell types                                I   N=           2
 0 0
Number of primitives per shell             I   N=           2
 1 1
Shell to atom map                          I   N=           2
 1 1
Alpha Orbital Energies                     R   N=           2
 -0.500000 0.100000
Alpha MO coefficients                      R   N=           4
 1.0 2.0
 3.0 4.0
Beta MO coefficients                       R   N=           4
 -1.0 -2.0
 -3.0 -4.0
Primitive exponents                        R   N=           2
 1.24 0.50
Contraction coefficients                   R   N=           2
 1.0 1.0
Coordinates of each shell                  R   N=           6
 0.0 0.0 0.0
 0.0 0.0 0.0
Total SCF Density                          R   N=           3
 0.5 0.1 0.4
"""


def test_fchk_deferred_index_loads_one_field_without_load_all(tmp_path: Path) -> None:
    path = tmp_path / "subset.fchk"
    path.write_text(_subset_fchk_text(), encoding="utf-8")

    pytest.importorskip("vtkmodules")
    from molecule_editor.core.fchk import FchkLazyFields, _parse_fchk_fields

    _title, _route, fields = _parse_fchk_fields(str(path), lazy_heavy_arrays=True)

    assert isinstance(fields, FchkLazyFields)
    assert fields.loaded_all is False
    assert "Alpha MO coefficients" in fields.deferred_index
    assert "Beta MO coefficients" in fields.deferred_labels
    assert fields.get("Number of atoms") == 1

    assert fields.get("Alpha MO coefficients") == [1.0, 2.0, 3.0, 4.0]
    assert fields.loaded_all is False
    assert "Alpha MO coefficients" not in fields.deferred_labels
    assert "Beta MO coefficients" in fields.deferred_labels
    assert "Total SCF Density" in fields.deferred_labels


def test_fchk_deferred_slice_does_not_materialize_full_field(tmp_path: Path) -> None:
    path = tmp_path / "subset.fchk"
    path.write_text(_subset_fchk_text(), encoding="utf-8")

    pytest.importorskip("vtkmodules")
    from molecule_editor.core.fchk import FchkLazyFields, _parse_fchk_fields

    _title, _route, fields = _parse_fchk_fields(str(path), lazy_heavy_arrays=True)
    assert isinstance(fields, FchkLazyFields)

    assert fields.get_array_slice("Alpha MO coefficients", 2, 2) == [3.0, 4.0]
    assert fields.loaded_all is False
    assert "Alpha MO coefficients" in fields.deferred_labels
    assert "Total SCF Density" in fields.deferred_labels

    eager = fields.as_eager_dict()
    assert fields.loaded_all is True
    assert eager["Beta MO coefficients"] == [-1.0, -2.0, -3.0, -4.0]
    assert eager["Total SCF Density"] == [0.5, 0.1, 0.4]
