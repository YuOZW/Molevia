from __future__ import annotations

import argparse
from pathlib import Path


def write_xyz(path: Path, atoms: int) -> None:
    lines = [str(atoms), f"synthetic linear carbon chain with {atoms} atoms"]
    for i in range(atoms):
        lines.append(f"C {i * 1.45:.6f} 0.000000 0.000000")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_lammps_dump(path: Path, frames: int, atoms: int) -> None:
    chunks: list[str] = []
    for frame in range(frames):
        chunks.extend([
            "ITEM: TIMESTEP",
            str(frame),
            "ITEM: NUMBER OF ATOMS",
            str(atoms),
            "ITEM: BOX BOUNDS pp pp pp",
            "0 100",
            "0 100",
            "0 100",
            "ITEM: ATOMS id type x y z",
        ])
        for atom_id in range(1, atoms + 1):
            chunks.append(f"{atom_id} 1 {atom_id * 0.1 + frame * 0.001:.4f} 0.0 0.0")
    path.write_text("\n".join(chunks) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic Molevia regression fixtures.")
    parser.add_argument("--out", type=Path, default=Path("tests/fixtures/generated"))
    parser.add_argument("--xyz-atoms", type=int, default=2000)
    parser.add_argument("--dump-frames", type=int, default=50)
    parser.add_argument("--dump-atoms", type=int, default=4)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    write_xyz(args.out / "synthetic_atoms.xyz", max(1, args.xyz_atoms))
    write_lammps_dump(args.out / "synthetic_dump.lammpstrj", max(1, args.dump_frames), max(1, args.dump_atoms))
    print(f"wrote synthetic fixtures to {args.out}")


if __name__ == "__main__":
    main()
