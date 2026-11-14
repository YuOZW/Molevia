from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.result_dashboard import result_dashboard_model_from_molecule
from molecule_editor.gui.trajectory_viewer import TrajectoryPlaybackModel
from molecule_editor.gui.thermo_plot_panel import ThermoPlotModel


def test_result_dashboard_model_summarizes_calculation_metadata():
    mol = Molecule("calc", "x", [Atom("H", 0, 0, 0)], metadata={
        "program_id": "xtb",
        "calculation_result": {
            "program_id": "xtb",
            "program": "xTB",
            "source_path": "x/xtb.log",
            "energies": [{"step": 1, "energy_hartree": -1.0, "label": "E"}],
            "charges": [{"atom_index": 0, "symbol": "H", "charge": 0.1, "kind": "xTB"}],
        },
    })
    model = result_dashboard_model_from_molecule(mol)
    assert model.program_id == "xtb"
    assert model.section("Energy timeline") is not None
    assert "xTB" in model.summary_text()


def test_trajectory_and_thermo_gui_models_from_metadata():
    mol = Molecule("frame", "traj", [Atom("C", 0, 0, 0)], metadata={
        "frame_count": 5,
        "frame_index": 2,
        "trajectory_timestep": 10,
        "thermo": {"columns": ["Step", "Temp"], "rows": [{"Step": 0, "Temp": 300}, {"Step": 10, "Temp": 310}]},
    })
    playback = TrajectoryPlaybackModel.from_molecule(mol)
    assert playback.clamp_frame(99) == 5
    thermo = ThermoPlotModel.from_metadata(mol.metadata)
    assert thermo.series("Temp") == ((0.0, 300.0), (10.0, 310.0))
