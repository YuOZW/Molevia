from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.trajectory import ThermoPoint, ThermoSeries, TrajectoryDataset, TrajectoryFrame, UnitCellFrame


def test_trajectory_dataset_attaches_calculation_metadata():
    mol = Molecule("f1", "traj.dump", [Atom("C", 0, 0, 0)], source_format="lammps_dump")
    frame = TrajectoryFrame(index=1, molecule=mol, timestep=25, cell=UnitCellFrame(0, 10, 0, 10, 0, 10))
    thermo = ThermoSeries(("Step", "Temp"), (ThermoPoint(25, {"Temp": 300.0}),))
    ds = TrajectoryDataset("LAMMPS", "traj.dump", (frame,), thermo=thermo)
    mols = ds.to_molecules()
    assert mols[0].metadata["trajectory_frame_count"] == 1
    assert mols[0].metadata["trajectory_cell"]["xhi"] == 10
    assert mols[0].metadata["trajectory_result"]["thermo"]["point_count"] == 1
