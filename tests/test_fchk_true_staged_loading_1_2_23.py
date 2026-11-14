from __future__ import annotations

import os
from pathlib import Path

import pytest


def _staged_fchk_text(*, coefficient_count: int = 16) -> str:
    coefficients = " ".join(str(float(index)) for index in range(1, coefficient_count + 1))
    return f"""Staged FCHK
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
Alpha Orbital Energies                     R   N=           4
 -1.000000 -0.500000 0.100000 0.500000
Alpha MO coefficients                      R   N=          {coefficient_count}
 {coefficients}
Total SCF Density                          R   N=          10
 1 0 1 0 1 0 1 0 1 0
Mulliken Charges                           R   N=           2
 -0.400000 0.400000
Dipole Moment                              R   N=           3
 0.000000 0.000000 0.500000
Cartesian Force Constants                  R   N=           3
 1.000000 0.100000 2.000000
"""


def test_geometry_pass_does_not_use_read_bytes_and_stops_before_heavy_payload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "staged.fchk"
    path.write_text(_staged_fchk_text(coefficient_count=20_000), encoding="utf-8")

    original_read_bytes = Path.read_bytes

    def fail_for_target(self: Path) -> bytes:
        if self == path:
            raise AssertionError("geometry-first pass must not read the whole FCHK into memory")
        return original_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", fail_for_target)

    from molecule_editor.core.fchk import FchkLazyFields, _parse_fchk_fields

    _title, _route, fields = _parse_fchk_fields(str(path), lazy_heavy_arrays=True)

    assert isinstance(fields, FchkLazyFields)
    assert fields.full_index_pending is True
    assert fields.full_index_ready is False
    assert fields.initial_scan_end_offset < path.stat().st_size // 4
    assert fields.get("Atomic numbers") == [8, 1]
    assert fields.get("Current cartesian coordinates") is not None
    assert fields.get("Alpha Orbital Energies") == [-1.0, -0.5, 0.1, 0.5]
    assert fields.full_index_ready is False


def test_first_deferred_access_builds_full_index_once_and_keeps_other_arrays_lazy(tmp_path: Path) -> None:
    path = tmp_path / "staged.fchk"
    path.write_text(_staged_fchk_text(), encoding="utf-8")

    from molecule_editor.core.fchk import FchkLazyFields, _parse_fchk_fields

    _title, _route, fields = _parse_fchk_fields(str(path), lazy_heavy_arrays=True)
    assert isinstance(fields, FchkLazyFields)
    assert fields.full_index_build_count == 0

    assert fields.get_array_slice("Alpha MO coefficients", 4, 4) == [5.0, 6.0, 7.0, 8.0]
    assert fields.full_index_ready is True
    assert fields.full_index_pending is False
    assert fields.full_index_build_count == 1
    assert "Alpha MO coefficients" in fields.deferred_labels
    assert "Total SCF Density" in fields.deferred_labels

    assert fields.get("Mulliken Charges") == [-0.4, 0.4]
    assert fields.full_index_build_count == 1
    assert fields.loaded_all is False
    assert "Total SCF Density" in fields.deferred_labels


def test_read_fchk_metadata_tracks_geometry_and_full_index_state(tmp_path: Path) -> None:
    path = tmp_path / "staged.fchk"
    path.write_text(_staged_fchk_text(), encoding="utf-8")

    from molecule_editor.core.fchk import FchkLazyFields, read_fchk

    mol = read_fchk(str(path))
    fchk = mol.metadata["fchk"]
    fields = fchk["fields"]

    assert isinstance(fields, FchkLazyFields)
    assert fchk["fchk_geometry_ready"] is True
    assert fchk["fchk_full_index_pending"] is True
    assert fchk["fchk_full_index_ready"] is False
    assert fchk["source_fingerprint"] == {
        "size": path.stat().st_size,
        "mtime_ns": path.stat().st_mtime_ns,
    }
    assert len(mol.atoms) == 2
    assert len(fchk["orbitals"]) == 4

    assert fields.get("Total SCF Density") == [1.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 0.0]
    assert fchk["fchk_full_index_pending"] is False
    assert fchk["fchk_full_index_ready"] is True
    assert fchk["fchk_full_index_build_count"] == 1



def test_preboundary_basis_field_load_does_not_force_full_index(tmp_path: Path) -> None:
    path = tmp_path / "basis_before_barrier.fchk"
    path.write_text(_staged_fchk_text(), encoding="utf-8")

    from molecule_editor.core.fchk import _parse_fchk_fields

    _title, _route, fields = _parse_fchk_fields(str(path), lazy_heavy_arrays=True)

    assert fields.get("Shell types") == [0, 0]
    assert fields.full_index_pending is True
    assert fields.full_index_build_count == 0


def test_hessian_request_builds_index_without_loading_unrelated_arrays(tmp_path: Path) -> None:
    path = tmp_path / "hessian.fchk"
    path.write_text(_staged_fchk_text(), encoding="utf-8")

    from molecule_editor.core.fchk import _parse_fchk_fields

    _title, _route, fields = _parse_fchk_fields(str(path), lazy_heavy_arrays=True)

    assert fields.get("Cartesian Force Constants") == [1.0, 0.1, 2.0]
    assert fields.full_index_build_count == 1
    assert fields.loaded_all is False
    assert "Total SCF Density" in fields.deferred_labels

def test_source_change_before_full_index_build_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "changed.fchk"
    path.write_text(_staged_fchk_text(), encoding="utf-8")

    from molecule_editor.core.fchk import FchkParseError, _parse_fchk_fields

    _title, _route, fields = _parse_fchk_fields(str(path), lazy_heavy_arrays=True)
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))

    with pytest.raises(FchkParseError, match="変更"):
        fields.get("Alpha MO coefficients")


def test_eager_mode_still_materializes_every_field(tmp_path: Path) -> None:
    path = tmp_path / "eager.fchk"
    path.write_text(_staged_fchk_text(), encoding="utf-8")

    from molecule_editor.core.fchk import FchkLazyFields, _parse_fchk_fields

    _title, _route, fields = _parse_fchk_fields(str(path), lazy_heavy_arrays=False)

    assert not isinstance(fields, FchkLazyFields)
    assert fields["Alpha MO coefficients"] == [float(index) for index in range(1, 17)]
    assert fields["Mulliken Charges"] == [-0.4, 0.4]
