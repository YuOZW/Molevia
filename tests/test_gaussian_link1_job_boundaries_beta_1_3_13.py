from __future__ import annotations

from pathlib import Path

import pytest

from molecule_editor.core.gaussian_log import _gaussian_job_ranges, read_gaussian_log_all


def _orientation(x: float, energy: float) -> str:
    return f"""
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          6           0        {x:0.6f}    0.000000    0.000000
      2          1           0        1.000000    0.000000    0.000000
 ---------------------------------------------------------------------
 SCF Done:  E(RHF) =  {energy: .10f}     A.U. after   8 cycles
"""


def _job(title: str, x: float, energy: float, *, termination: str | None = None, entering: bool = False) -> str:
    prefix = " Entering Link 1 = /g16/l1.exe PID= 1234.\n" if entering else ""
    ending = f" {termination}\n" if termination else ""
    return (
        prefix
        + " ----------------------------------------------------------------------\n"
        + " #p hf/sto-3g sp\n"
        + " ----------------------------------------------------------------------\n"
        + f" {title}\n"
        + " ----------------------------------------------------------------------\n"
        + " Charge = 0 Multiplicity = 1\n"
        + _orientation(x, energy)
        + ending
    )


def _ranges(text: str) -> list[tuple[int, int]]:
    return _gaussian_job_ranges(text.splitlines())


def test_1_3_13_single_job_remains_one_job() -> None:
    text = _job("single", 0.0, -40.0, termination="Normal termination of Gaussian 16", entering=True)
    assert len(_ranges(text)) == 1


@pytest.mark.parametrize("separator", ["--Link1--", "Link 1", "Link1"])
def test_1_3_13_standalone_link1_separators_split_two_jobs(separator: str) -> None:
    text = _job("job one", 0.0, -40.0, entering=True)
    text += f"\n {separator}\n"
    text += _job("job two", 0.2, -41.0)
    assert len(_ranges(text)) == 2


def test_1_3_13_separator_and_entering_link1_are_coalesced_to_one_boundary() -> None:
    text = _job("job one", 0.0, -40.0, entering=True)
    text += "\n --Link1--\n\n Leave Link 9999 at Sat Sep 5\n"
    text += _job("job two", 0.2, -41.0, entering=True)
    assert len(_ranges(text)) == 2


def test_1_3_13_separator_and_entering_are_coalesced_even_when_route_is_echoed_between() -> None:
    first = _job("job one", 0.0, -40.0, entering=True)
    second = _job("job two", 0.2, -41.0, entering=True)
    entering, rest = second.split("\n", 1)
    text = first + "\n --Link1--\n #p hf/sto-3g sp\n" + entering + "\n" + rest
    assert len(_ranges(text)) == 2


@pytest.mark.parametrize(
    "noise",
    [
        " Link101\n",
        " #p hf/sto-3g geom=check ! Link1 workflow description\n",
        " This sentence mentions Link1 but is not a separator.\n",
        " Link 1 is discussed here rather than used as a separator.\n",
    ],
)
def test_1_3_13_link1_mentions_are_not_boundaries(noise: str) -> None:
    text = _job("job one", 0.0, -40.0, entering=True)
    text += noise
    text += " Additional ordinary output without a new Gaussian header.\n"
    assert len(_ranges(text)) == 1


def test_1_3_13_existing_internal_job_step_marker_still_splits() -> None:
    text = _job("job one", 0.0, -40.0, entering=True)
    text += "\n Link1:  Proceeding to internal job step number  2.\n"
    text += _job("job two", 0.2, -41.0)
    assert len(_ranges(text)) == 2


def test_1_3_13_file_without_initial_entering_link1_keeps_first_job() -> None:
    text = _job("job one", 0.0, -40.0)
    text += "\n --Link1--\n"
    text += _job("job two", 0.2, -41.0)
    assert len(_ranges(text)) == 2
    assert _ranges(text)[0][0] == 0


def test_1_3_13_termination_status_and_titles_stay_with_correct_jobs(tmp_path: Path) -> None:
    text = _job("job one", 0.0, -40.0, entering=True)
    text += "\n --Link1--\n\n Entering Link 1 = /g16/l1.exe PID= 5678.\n"
    text += _job("job two", 0.2, -41.0, termination="Error termination via Lnk1e in /g16/l9999.exe")
    path = tmp_path / "multi_link1.log"
    path.write_text(text, encoding="utf-8")

    molecules = read_gaussian_log_all(str(path))

    assert len(molecules) == 2
    assert [mol.metadata["job_index"] for mol in molecules] == [1, 2]
    assert [mol.metadata["job_title"] for mol in molecules] == ["job one", "job two"]
    assert [mol.metadata["termination_status"] for mol in molecules] == ["normal", "error"]
    assert [mol.metadata["latest_energy_hartree"] for mol in molecules] == pytest.approx([-40.0, -41.0])
