from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest


def _geometry_first_fchk_text() -> str:
    return """Geometry-first FCHK
#p wb97xd/6-31g(d)
Number of atoms                            I                2
Charge                                     I                0
Multiplicity                               I                1
Number of alpha electrons                  I                1
Number of beta electrons                   I                1
Number of basis functions                  I                4
Number of independent functions            I                4
Total Energy                               R       -7.500000000000E+01
Atomic numbers                             I   N=           2
 8 1
Current cartesian coordinates              R   N=           6
 0.000000 0.000000 0.000000 0.000000 0.000000 1.800000
Mulliken Charges                           R   N=           2
 -0.400000 0.400000
Dipole Moment                              R   N=           3
 0.000000 0.000000 0.500000
Alpha Orbital Energies                     R   N=           4
 -1.000000 -0.500000 0.100000 0.500000
Shell types                                I   N=           2
 0 0
Number of primitives per shell             I   N=           2
 1 1
Shell to atom map                          I   N=           2
 1 2
Primitive exponents                        R   N=           2
 1.240000 0.500000
Contraction coefficients                   R   N=           2
 1.000000 1.000000
Coordinates of each shell                  R   N=           6
 0.000000 0.000000 0.000000 0.000000 0.000000 1.800000
Alpha MO coefficients                      R   N=          16
 1 2 3 4 5
 6 7 8 9 10
 11 12 13 14 15
 16
Total SCF Density                          R   N=          10
 1 0 1 0 1
 0 1 0 1 0
"""


def test_importing_fchk_reader_does_not_import_rendering_dependencies() -> None:
    root = Path(__file__).resolve().parents[1]
    code = r'''
import json, sys
import molecule_editor.core.fchk
blocked = [
    name for name in sys.modules
    if name == "molecule_editor.vtk_minimal"
    or name == "molecule_editor.core.orbital_grid"
    or name == "molecule_editor.rendering.volume"
    or name.startswith("vtkmodules")
]
print(json.dumps(blocked))
'''
    env = dict(os.environ)
    env["PYTHONPATH"] = str(root)
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=root,
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )
    assert json.loads(result.stdout.strip().splitlines()[-1]) == []


def test_geometry_first_parser_defers_basis_density_and_coefficients(tmp_path: Path) -> None:
    path = tmp_path / "geometry_first.fchk"
    path.write_text(_geometry_first_fchk_text(), encoding="utf-8")

    from molecule_editor.core.fchk import FchkLazyFields, _parse_fchk_fields

    _title, _route, fields = _parse_fchk_fields(str(path), lazy_heavy_arrays=True)

    assert isinstance(fields, FchkLazyFields)
    assert fields.get("Atomic numbers") == [8, 1]
    assert len(fields.get("Current cartesian coordinates")) == 6
    assert fields.get("Alpha Orbital Energies") == [-1.0, -0.5, 0.1, 0.5]
    assert fields.get("Mulliken Charges") == [-0.4, 0.4]
    assert "Shell types" in fields.deferred_labels
    assert "Number of primitives per shell" in fields.deferred_labels
    assert "Shell to atom map" in fields.deferred_labels
    assert "Primitive exponents" in fields.deferred_labels
    assert "Alpha MO coefficients" in fields.deferred_labels
    assert "Total SCF Density" in fields.deferred_labels
    assert fields.loaded_all is False


def test_read_fchk_keeps_basis_details_pending_but_builds_orbital_summary(tmp_path: Path) -> None:
    path = tmp_path / "geometry_first.fchk"
    path.write_text(_geometry_first_fchk_text(), encoding="utf-8")

    from molecule_editor.core.fchk import FchkLazyFields, read_fchk

    mol = read_fchk(str(path))
    fchk = mol.metadata["fchk"]
    fields = fchk["fields"]

    assert len(mol.atoms) == 2
    assert len(fchk["orbitals"]) == 4
    assert isinstance(fields, FchkLazyFields)
    assert "Shell types" in fields.deferred_labels
    assert fchk["basis_details_pending"] is True
    assert fchk["basis_shell_types"] == []
    assert fchk["basis_function_counts"] == []
    assert "Alpha MO coefficients" in fchk["lazy_deferred_fields"]


def test_lazy_field_access_detects_source_modification(tmp_path: Path) -> None:
    path = tmp_path / "modified.fchk"
    path.write_text(_geometry_first_fchk_text(), encoding="utf-8")

    from molecule_editor.core.fchk import FchkParseError, _parse_fchk_fields

    _title, _route, fields = _parse_fchk_fields(str(path), lazy_heavy_arrays=True)
    original = path.read_text(encoding="utf-8")
    path.write_text(original + "\n", encoding="utf-8")
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))

    with pytest.raises(FchkParseError, match="変更"):
        fields.get("Alpha MO coefficients")


def test_lazy_field_access_detects_source_deletion(tmp_path: Path) -> None:
    path = tmp_path / "deleted.fchk"
    path.write_text(_geometry_first_fchk_text(), encoding="utf-8")

    from molecule_editor.core.fchk import FchkParseError, _parse_fchk_fields

    _title, _route, fields = _parse_fchk_fields(str(path), lazy_heavy_arrays=True)
    path.unlink()

    with pytest.raises(FchkParseError, match="見つかりません"):
        fields.get("Total SCF Density")


def test_visualization_module_is_loaded_only_when_preview_is_requested(tmp_path: Path) -> None:
    path = tmp_path / "geometry_first.fchk"
    path.write_text(_geometry_first_fchk_text(), encoding="utf-8")

    # Another test may have exercised the visualization module earlier in the
    # same pytest process.  Remove only that optional implementation module so
    # this test verifies fchk.py's lazy import contract rather than test order.
    sys.modules.pop("molecule_editor.core.fchk_visualization", None)
    from molecule_editor.core import fchk

    assert "molecule_editor.core.fchk_visualization" not in sys.modules
    with pytest.raises(ValueError, match="分子がありません"):
        fchk.make_fchk_orbital_preview_cube(None, {})
    assert "molecule_editor.core.fchk_visualization" in sys.modules
