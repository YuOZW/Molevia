from pathlib import Path

from molecule_editor.core.lammps_dump import is_lammps_dump, read_lammps_dump_all, read_lammps_dump_dataset
from molecule_editor.core.molecule_io import read_structure_file


def _dump_text() -> str:
    return """ITEM: TIMESTEP
0
ITEM: NUMBER OF ATOMS
2
ITEM: BOX BOUNDS pp pp pp
0 10
0 10
0 10
ITEM: ATOMS id type x y z
2 2 0.0 0.0 0.74
1 1 0.0 0.0 0.0
ITEM: TIMESTEP
10
ITEM: NUMBER OF ATOMS
2
ITEM: BOX BOUNDS pp pp pp
0 10
0 10
0 10
ITEM: ATOMS id type x y z
1 1 0.0 0.0 0.0
2 2 0.0 0.0 0.75
"""


def test_lammps_dump_reader_returns_ordered_frames(tmp_path: Path):
    dump = tmp_path / "traj.lammpstrj"
    dump.write_text(_dump_text(), encoding="utf-8")
    assert is_lammps_dump(dump)
    dataset = read_lammps_dump_dataset(dump)
    assert dataset.frame_count == 2
    assert dataset.frames[0].timestep == 0
    assert [a.symbol for a in dataset.frames[0].molecule.atoms] == ["C", "H"]
    mols = read_lammps_dump_all(dump)
    assert len(mols) == 2
    assert mols[1].metadata["trajectory_timestep"] == 10


def test_read_structure_file_reads_lammps_dump(tmp_path: Path):
    dump = tmp_path / "traj.dump"
    dump.write_text(_dump_text(), encoding="utf-8")
    mols = read_structure_file(str(dump))
    assert len(mols) == 2
    assert mols[0].metadata["program_id"] == "lammps"
