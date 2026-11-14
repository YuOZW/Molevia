from __future__ import annotations

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.trajectory_viewer import (
    TrajectoryPlaybackModel,
    extract_trajectory_frame_as_editable_copy,
    trajectory_energy_points,
    trajectory_frame_rows,
    trajectory_frames_for_molecule,
    trajectory_model_with_selected_frame,
)


def _frame(index: int, *, path: str = "traj.xyz", program: str = "", energy: float | None = None) -> Molecule:
    md = {
        "multi_structure_document": True,
        "multi_structure_count": 3,
        "frame_index": index,
        "frame_count": 3,
        "file_path": path,
    }
    if program:
        md["program_id"] = program.lower()
        md["program"] = program
    if energy is not None:
        md["latest_energy_hartree"] = energy
    return Molecule(
        f"frame{index}",
        path,
        [Atom("C", float(index), 0.0, 0.0), Atom("H", float(index), 0.0, 1.0)],
        source_format="xyz",
        metadata=md,
        read_only=True,
    )


def test_1_1_83_multi_structure_frames_use_common_trajectory_api() -> None:
    mols = [_frame(1, energy=-1.0), _frame(2, energy=-2.0), _frame(3, energy=-1.5)]

    records = trajectory_frames_for_molecule(mols, mols[1])
    assert [record.index for record in records] == [1, 2, 3]

    model = TrajectoryPlaybackModel.from_molecules(mols, mols[1])
    assert model.has_trajectory
    assert model.current_frame == 2
    assert trajectory_energy_points(model) == ((1.0, -1.0), (2.0, -2.0), (3.0, -1.5))
    assert trajectory_frame_rows(model)[1]["selected"] is True


def test_1_1_83_gaussian_optimization_frames_share_same_frame_model() -> None:
    mols = [
        _frame(1, path="opt.log", program="Gaussian", energy=-76.0),
        _frame(2, path="opt.log", program="Gaussian", energy=-76.1),
        _frame(3, path="opt.log", program="Gaussian", energy=-76.2),
    ]
    for mol in mols:
        mol.source_format = "log"
        mol.metadata["optimization_step"] = mol.metadata["frame_index"]

    model = TrajectoryPlaybackModel.from_molecules(mols, mols[0])
    assert model.frame_count == 3
    assert model.program == "Gaussian"
    assert model.frame_record(3).molecule is mols[2]
    assert trajectory_energy_points(model)[-1] == (3.0, -76.2)


def test_1_1_83_selected_frame_model_and_editable_copy() -> None:
    mols = [_frame(1), _frame(2), _frame(3)]
    model = TrajectoryPlaybackModel.from_molecules(mols, mols[0])

    selected = trajectory_model_with_selected_frame(model, 3)
    assert selected.current_frame == 3
    assert selected.frame_record().molecule is mols[2]

    editable = extract_trajectory_frame_as_editable_copy(selected, 3)
    assert editable is not None
    assert editable.read_only is False
    assert editable.modified is True
    assert editable.metadata["editable_copy"] is True
    assert editable.metadata["trajectory_extracted_frame_index"] == 3
    assert editable.metadata["editable_copy_of_name"] == "frame3"
    assert len(editable.atoms) == len(mols[2].atoms)
