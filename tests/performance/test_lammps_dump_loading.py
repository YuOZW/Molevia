import pytest

pytestmark = pytest.mark.performance

from pathlib import Path

from molecule_editor.core.lammps_dump import read_lammps_dump_dataset


def test_lammps_dump_loading_smoke(tmp_path: Path) -> None:
    frames = []
    for step in range(12):
        frames.append(
            "\n".join(
                [
                    "ITEM: TIMESTEP",
                    str(step),
                    "ITEM: NUMBER OF ATOMS",
                    "4",
                    "ITEM: BOX BOUNDS pp pp pp",
                    "0 10",
                    "0 10",
                    "0 10",
                    "ITEM: ATOMS id type x y z",
                    f"1 3 {0.0 + step*0.01:.3f} 0.0 0.0",
                    "2 2 1.0 0.0 0.0",
                    "3 2 0.0 1.0 0.0",
                    "4 1 0.0 0.0 1.0",
                ]
            )
        )
    path = tmp_path / "dump.lammpstrj"
    path.write_text("\n".join(frames) + "\n", encoding="utf-8")
    dataset = read_lammps_dump_dataset(path)
    assert len(dataset.frames) == 12
    assert len(dataset.frames[0].molecule.atoms) == 4
