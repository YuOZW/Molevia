import pytest

pytestmark = pytest.mark.performance

from pathlib import Path

from molecule_editor.core.lammps_dump import read_lammps_dump_dataset
from molecule_editor.core.molecule_io import read_xyz
from molecule_editor.core.performance_profiles import performance_case
from molecule_editor.core.volume_analysis import estimate_volume_memory


def test_synthetic_xyz_load_case_uses_profile_size(tmp_path: Path) -> None:
    case = performance_case("synthetic_xyz_load")
    n_atoms = min(case.active_size(heavy=False), 2000)
    path = tmp_path / "synthetic.xyz"
    lines = [str(n_atoms), "synthetic XYZ performance smoke"]
    for i in range(n_atoms):
        lines.append(f"C {i * 1.6:.3f} 0.0 0.0")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    mol = read_xyz(str(path))
    assert len(mol.atoms) == n_atoms


def test_synthetic_lammps_dump_preview_case_uses_profile_size(tmp_path: Path) -> None:
    case = performance_case("lammps_dump_preview")
    frames = min(case.active_size(heavy=False), 50)
    chunks: list[str] = []
    for step in range(frames):
        chunks.extend([
            "ITEM: TIMESTEP",
            str(step),
            "ITEM: NUMBER OF ATOMS",
            "2",
            "ITEM: BOX BOUNDS pp pp pp",
            "0 5",
            "0 5",
            "0 5",
            "ITEM: ATOMS id type x y z",
            f"1 3 {step * 0.01:.3f} 0 0",
            "2 2 1 0 0",
        ])
    path = tmp_path / "dump.lammpstrj"
    path.write_text("\n".join(chunks) + "\n", encoding="utf-8")
    dataset = read_lammps_dump_dataset(path)
    assert len(dataset.frames) == frames


def test_128_cubed_heavy_grid_memory_is_documented_not_allocated() -> None:
    case = performance_case("volume_grid_memory")
    edge = case.active_size(heavy=True)
    estimate = estimate_volume_memory((edge, edge, edge), arrays=3)
    assert estimate.voxels == edge**3
    assert estimate.working_bytes == edge**3 * 4 * 3
