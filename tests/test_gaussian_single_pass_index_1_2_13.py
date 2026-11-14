from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from molecule_editor.core.gaussian_job_index import GaussianEnergyHistoryView, GaussianSharedMetadata
from molecule_editor.core.gaussian_log import read_gaussian_log_all


def _orientation(step: int, energy: float, force: float, charge: float) -> str:
    x = 0.01 * step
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
 Cartesian Forces:  Max     0.000100 RMS     0.000050
 -------------------------------------------------------------------
 Center     Atomic                   Forces (Hartrees/Bohr)
 Number     Number              X              Y              Z
 -------------------------------------------------------------------
      1          6        {force: .6f}       0.000000       0.000000
      2          1       -{force: .6f}       0.000000       0.000000
 -------------------------------------------------------------------
 Mulliken charges:
               1
      1  C   {charge: .6f}
      2  H  {-charge: .6f}
 Sum of Mulliken charges =   0.00000
"""


def _multi_step_log(step_count: int = 4) -> str:
    body = [
        " Entering Gaussian System\n",
        " ----------------------------------------------------------------------\n",
        " #p hf/sto-3g opt\n",
        " ----------------------------------------------------------------------\n",
        " Indexed optimization\n",
        " ----------------------------------------------------------------------\n",
        " Charge = 0 Multiplicity = 1\n",
    ]
    for step in range(1, step_count + 1):
        body.append(_orientation(step, -37.0 - step / 10.0, step / 100.0, step / 1000.0))
    body.append(" Normal termination of Gaussian\n")
    return "".join(body)


def test_gaussian_builds_one_job_index_and_preserves_frame_results(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "multi.log"
    path.write_text(_multi_step_log(4), encoding="utf-8")

    import molecule_editor.core.gaussian_log as gaussian_log

    original = gaussian_log.build_gaussian_job_index
    calls: list[tuple[int, int]] = []

    def counted(lines: Any, start: int, end: int, **kwargs: Any):  # noqa: ANN201
        calls.append((start, end))
        return original(lines, start, end, **kwargs)

    monkeypatch.setattr(gaussian_log, "build_gaussian_job_index", counted)
    molecules = read_gaussian_log_all(str(path))

    assert calls and len(calls) == 1
    assert len(molecules) == 4
    assert [mol.metadata["latest_energy_hartree"] for mol in molecules] == pytest.approx(
        [-37.1, -37.2, -37.3, -37.4]
    )
    assert [mol.metadata["coordinate_title"] for mol in molecules] == [
        "Opt.1: E=-37.1000000000",
        "Opt.2: E=-37.2000000000",
        "Opt.3: E=-37.3000000000",
        "Opt.4: E=-37.4000000000",
    ]
    assert [mol.metadata["forces_hartree_per_bohr"][0][0] for mol in molecules] == pytest.approx(
        [0.01, 0.02, 0.03, 0.04]
    )
    # Preserve the previous reader contract: the last complete Mulliken table is
    # attached to all frames in the job.
    assert [mol.atoms[0].charge for mol in molecules] == pytest.approx([0.004] * 4)


def test_gaussian_z_matrix_orientation_blocks_are_indexed(tmp_path: Path) -> None:
    path = tmp_path / "z_matrix_orientation.log"
    path.write_text(_multi_step_log(2).replace("Standard orientation:", "Z-Matrix orientation:"), encoding="utf-8")

    molecules = read_gaussian_log_all(str(path))

    assert len(molecules) == 2
    assert [len(molecule.atoms) for molecule in molecules] == [2, 2]
    assert [molecule.atoms[0].x for molecule in molecules] == pytest.approx([0.01, 0.02])


def test_gaussian_energy_histories_are_prefix_views_not_copied_lists(tmp_path: Path) -> None:
    path = tmp_path / "multi.log"
    path.write_text(_multi_step_log(4), encoding="utf-8")

    molecules = read_gaussian_log_all(str(path))
    histories = [mol.metadata["energies_hartree"] for mol in molecules]

    assert all(isinstance(history, GaussianEnergyHistoryView) for history in histories)
    assert [list(history) for history in histories] == [
        [],
        [-37.1],
        [-37.1, -37.2],
        [-37.1, -37.2, -37.3],
    ]
    assert histories[0]._values is histories[-1]._values  # shared immutable job tuple


def test_gaussian_job_metadata_is_shared_immutable_and_deepcopy_safe(tmp_path: Path) -> None:
    path = tmp_path / "multi.log"
    path.write_text(_multi_step_log(3), encoding="utf-8")

    molecules = read_gaussian_log_all(str(path))
    shared = molecules[0].metadata["gaussian_job_shared_metadata"]

    assert isinstance(shared, GaussianSharedMetadata)
    assert all(mol.metadata["gaussian_job_shared_metadata"] is shared for mol in molecules)
    assert shared["job_type"] == "構造最適化"
    assert deepcopy(shared) is shared
    with pytest.raises(TypeError):
        shared["job_type"] = "changed"  # type: ignore[index]


def test_many_frame_log_uses_linear_indexed_metadata_contract(tmp_path: Path) -> None:
    path = tmp_path / "many.log"
    path.write_text(_multi_step_log(81), encoding="utf-8")

    molecules = read_gaussian_log_all(str(path))

    assert len(molecules) == 81
    assert all(mol.metadata["gaussian_job_indexed"] is True for mol in molecules)
    assert len(molecules[-1].metadata["energies_hartree"]) == 80
    assert molecules[-1].metadata["latest_energy_hartree"] == pytest.approx(-45.1)
    assert len({id(mol.metadata["gaussian_job_shared_metadata"]) for mol in molecules}) == 1
