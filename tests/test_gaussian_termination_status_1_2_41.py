from __future__ import annotations

from pathlib import Path

import pytest

from molecule_editor.core.gaussian_job_index import build_gaussian_job_index
from molecule_editor.core.gaussian_log import read_gaussian_log_all
from molecule_editor.gui.result_dashboard import result_dashboard_model_from_molecule


def _orientation(x: float = 0.0) -> str:
    return f"""
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          6           0        {x:0.6f}    0.000000    0.000000
      2          1           0        1.000000    0.000000    0.000000
 ---------------------------------------------------------------------
 SCF Done:  E(RHF) =  -40.1234567890     A.U. after   8 cycles
"""


def _gaussian_job(*, termination: str | None, title: str = "Termination regression", x: float = 0.0) -> str:
    ending = f" {termination}\n" if termination else ""
    return f""" Entering Link 1 = /g16/l1.exe PID= 1234.
 ----------------------------------------------------------------------
 #p hf/sto-3g sp
 ----------------------------------------------------------------------
 {title}
 ----------------------------------------------------------------------
 Charge = 0 Multiplicity = 1
{_orientation(x)}{ending}"""


def test_1_2_41_single_pass_index_classifies_normal_error_and_incomplete_jobs() -> None:
    cases = (
        ("Normal termination of Gaussian 16", "normal"),
        ("Error termination via Lnk1e in /g16/l9999.exe", "error"),
        (None, "incomplete"),
    )
    for termination, expected in cases:
        lines = _gaussian_job(termination=termination).splitlines()
        index = build_gaussian_job_index(
            lines,
            0,
            len(lines),
            route_text="#p hf/sto-3g sp",
            optimization_row_names=(),
        )
        assert index.termination_status == expected
        if termination is None:
            assert index.termination_line_index is None
            assert index.termination_message == ""
        else:
            assert index.termination_line_index is not None
            assert termination in index.termination_message


def test_1_2_41_reader_propagates_incomplete_status_without_discarding_last_structure(tmp_path: Path) -> None:
    path = tmp_path / "truncated.log"
    path.write_text(_gaussian_job(termination=None), encoding="utf-8")

    molecules = read_gaussian_log_all(str(path))

    assert len(molecules) == 1
    mol = molecules[0]
    assert len(mol.atoms) == 2
    assert mol.metadata["latest_energy_hartree"] == pytest.approx(-40.1234567890)
    assert mol.metadata["termination_status"] == "incomplete"
    assert mol.metadata["termination_status_label"] == "Incomplete"
    assert mol.metadata["termination_line_index"] is None
    assert mol.metadata["termination_message"] == ""
    messages = list(mol.metadata["gaussian_messages"])
    incomplete = [row for row in messages if row.get("code") == "incomplete_job"]
    assert len(incomplete) == 1
    assert incomplete[0]["severity"] == "warning"
    assert "termination marker" in incomplete[0]["text"]
    assert "termination marker" in str(mol.metadata["gaussian_messages_summary"])

    jobs = mol.metadata["calculation_overview"]["jobs"]
    assert jobs[0]["termination_status"] == "incomplete"
    assert mol.metadata["calculation_overview"]["termination_status"] == "incomplete"


def test_1_2_41_error_termination_is_structured_and_remains_an_error_message(tmp_path: Path) -> None:
    path = tmp_path / "failed.log"
    marker = "Error termination via Lnk1e in /g16/l9999.exe"
    path.write_text(_gaussian_job(termination=marker), encoding="utf-8")

    mol = read_gaussian_log_all(str(path))[-1]

    assert mol.metadata["termination_status"] == "error"
    assert mol.metadata["termination_status_label"] == "Error termination"
    assert marker in mol.metadata["termination_message"]
    messages = list(mol.metadata["gaussian_messages"])
    assert any(row.get("severity") == "error" and "Error termination" in row.get("text", "") for row in messages)
    assert not any(row.get("code") == "incomplete_job" for row in messages)


def test_1_2_41_multijob_file_keeps_independent_termination_statuses(tmp_path: Path) -> None:
    path = tmp_path / "link1.log"
    text = _gaussian_job(termination=None, title="job one", x=0.0)
    text += "\n Link1:  Proceeding to internal job step number  2.\n"
    text += """ ----------------------------------------------------------------------
 #p hf/sto-3g sp
 ----------------------------------------------------------------------
 job two
 ----------------------------------------------------------------------
 Charge = 0 Multiplicity = 1
"""
    text += _orientation(0.2)
    path.write_text(text, encoding="utf-8")

    molecules = read_gaussian_log_all(str(path))

    assert len(molecules) == 2
    assert [mol.metadata["job_index"] for mol in molecules] == [1, 2]
    assert [mol.metadata["termination_status"] for mol in molecules] == ["normal", "incomplete"]
    overview = molecules[-1].metadata["calculation_overview"]
    assert [job["termination_status"] for job in overview["jobs"]] == ["normal", "incomplete"]
    assert overview["termination_status"] == "incomplete"


def test_1_2_41_result_dashboard_exposes_termination_status(tmp_path: Path) -> None:
    path = tmp_path / "normal.log"
    path.write_text(_gaussian_job(termination="Normal termination of Gaussian 16"), encoding="utf-8")
    mol = read_gaussian_log_all(str(path))[-1]

    model = result_dashboard_model_from_molecule(mol)
    summary = model.section("Summary")
    assert summary is not None
    termination_rows = [row for row in summary.rows if row.get("property") == "終了状態"]
    assert termination_rows == [{"property": "終了状態", "value": "Normal termination"}]
