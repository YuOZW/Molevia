from __future__ import annotations

from pathlib import Path

import pytest


def _minimal_gaussian_log() -> str:
    return """
 Entering Gaussian System
 ----------------------------------------------------------------------
 #p hf/sto-3g sp
 ----------------------------------------------------------------------
 Header index smoke
 ----------------------------------------------------------------------
 Charge = 0 Multiplicity = 1
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          1           0        0.000000    0.000000    0.000000
 ---------------------------------------------------------------------
 SCF Done:  E(RHF) =  -0.5000000000     A.U. after   1 cycles
 Normal termination of Gaussian
""".lstrip()


def test_gaussian_header_offset_index_extracts_route_title_and_charge_without_legacy_rescans(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "header.log"
    path.write_text(_minimal_gaussian_log(), encoding="utf-8")

    import molecule_editor.core.gaussian_log as glog

    # These functions previously performed separate header rescans in the hot
    # parse_job.header path.  1.1.130 should get the same data from the single
    # offset index for normal dashed Gaussian headers.
    monkeypatch.setattr(glog, "_gaussian_route_lines", lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("legacy route rescan")))
    monkeypatch.setattr(glog, "_gaussian_route_title", lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("legacy title rescan")))
    monkeypatch.setattr(glog, "_extract_charge_multiplicity", lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("legacy charge rescan")))

    mol = glog.read_gaussian_log_all(str(path))[0]

    assert mol.metadata["route_text"].startswith("#p hf/sto-3g")
    assert mol.metadata["job_title"] == "Header index smoke"
    assert "Charge =" in mol.metadata["charge_multiplicity"]


def test_gaussian_header_offset_index_is_lightweight() -> None:
    from molecule_editor.core.gaussian_log import _gaussian_header_offset_index

    lines = _minimal_gaussian_log().splitlines()
    info = _gaussian_header_offset_index(lines, 0, len(lines))

    assert info["route_text"].startswith("#p hf/sto-3g")
    assert info["title"] == "Header index smoke"
    assert info["charge_multiplicity"].strip() == "Charge =  0 Multiplicity = 1"
    assert info["route_start"] >= 0
    assert info["charge_line"] > info["route_start"]
