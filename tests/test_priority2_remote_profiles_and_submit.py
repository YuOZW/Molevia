from __future__ import annotations

import importlib
from pathlib import Path

from molecule_editor.core.calculation_input import CalculationInput, Coordinate, Program
from molecule_editor.core.remote_profiles import RemoteProfile, SchedulerType
from molecule_editor.core.remote_submit_preview import build_remote_submit_preview


def _water_calc(program: Program = Program.GAUSSIAN) -> CalculationInput:
    return CalculationInput(
        title="water remote",
        program=program,
        coordinates=(Coordinate("O", 0, 0, 0), Coordinate("H", 0, 0, 1), Coordinate("H", 1, 0, 0)),
    )


def _profile() -> RemoteProfile:
    return RemoteProfile(
        name="lab-slurm",
        host="cluster.local",
        user="user",
        scheduler=SchedulerType.SLURM,
        remote_workdir="/work/molevia",
        program_commands={"gaussian": "g16 < {input} > {log}"},
    )


def test_remote_submit_preview_contains_script_and_paths():
    preview = build_remote_submit_preview(_water_calc(), _profile())
    assert preview.is_ready
    assert preview.program_id == "gaussian"
    assert preview.input_filename.endswith(".gjf")
    assert "remote dir:" in preview.summary_text()
    assert "#SBATCH" in preview.submit_script_text
    edited = preview.with_user_script(preview.submit_script_text + "\necho done\n")
    assert edited.dirty
    assert "echo done" in edited.script_for_submission


def test_remote_profile_manager_model_validates_and_roundtrips(tmp_path: Path):
    module = importlib.import_module("molecule_editor.gui" + ".remote_profile_dialog_model")
    model = module.RemoteProfileManagerModel([_profile()])
    assert model.names() == ["lab-slurm"]
    assert model.validate(_profile()).ok
    bad = RemoteProfile(name="bad", host="cluster.example.jp")
    assert not model.validate(bad).ok
    clone = model.duplicate("lab-slurm")
    assert clone is not None and clone.name.startswith("lab-slurm_copy")
    out = tmp_path / "profiles.json"
    model.save(out)
    loaded = module.RemoteProfileManagerModel.from_file(out)
    assert "lab-slurm" in loaded.names()
