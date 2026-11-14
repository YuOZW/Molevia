from pathlib import Path

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.result_dashboard import result_dashboard_model_from_molecule
from molecule_editor.gui.trajectory_viewer import (
    TrajectoryPlaybackModel,
    trajectory_export_plan,
    trajectory_frames_for_molecule,
)


def test_priority4_result_dashboard_sections_and_exports():
    mol = Molecule(
        "calc",
        "calc.log",
        [Atom("H", 0, 0, 0)],
        metadata={
            "program_id": "gaussian",
            "calculation_result": {
                "program_id": "gaussian",
                "program": "Gaussian",
                "source_path": "calc.log",
                "title": "water opt",
                "method": "B3LYP",
                "basis": "6-31G(d)",
                "energies": [{"step": 1, "energy_hartree": -76.0, "label": "SCF"}],
                "frequencies": [{"index": 1, "frequency_cm1": 1600.0, "ir_intensity": 10.0}],
                "charges": [{"atom_index": 0, "symbol": "H", "charge": 0.1, "kind": "Mulliken"}],
                "dipole_debye": {"x": 0.0, "y": 0.0, "z": 1.2, "magnitude": 1.2},
            },
        },
    )
    model = result_dashboard_model_from_molecule(mol)
    assert model.program_id == "gaussian"
    assert model.section("Summary") is not None
    assert model.section("Energy timeline") is not None
    assert model.section("Frequencies") is not None
    assert model.section("Atomic charges") is not None
    bundle = model.export_bundle()
    assert "summary.md" in bundle
    assert any(name.endswith("energy_timeline.tsv") for name in bundle)
    assert "B3LYP" in model.to_markdown()


def test_priority4_trajectory_model_groups_frames_and_exports(tmp_path: Path):
    mols = []
    for i, step in enumerate([0, 10, 20], start=1):
        mols.append(
            Molecule(
                f"f{i}",
                "dump.lammpstrj",
                [Atom("C", i, 0, 0)],
                metadata={
                    "program": "LAMMPS",
                    "program_id": "lammps",
                    "trajectory_result": {
                        "program": "LAMMPS",
                        "source_path": "dump.lammpstrj",
                        "frame_count": 3,
                        "thermo": {
                            "columns": ["Step", "Temp"],
                            "rows": [{"Step": 0, "Temp": 300}, {"Step": 10, "Temp": 305}],
                        },
                    },
                    "trajectory_frame_index": i,
                    "trajectory_frame_count": 3,
                    "trajectory_timestep": step,
                },
            )
        )
    records = trajectory_frames_for_molecule(mols, mols[1])
    assert [r.index for r in records] == [1, 2, 3]
    model = TrajectoryPlaybackModel.from_molecules(mols, mols[1])
    assert model.has_trajectory
    assert model.clamp_frame(99) == 3
    assert model.thermo_series("Temp") == ((0.0, 300.0), (10.0, 305.0))
    plan = trajectory_export_plan(model, tmp_path)
    assert plan[0]["file"].endswith("frame_00001.png")
    assert len(plan) == 3
