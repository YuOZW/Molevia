from __future__ import annotations

"""LAMMPS dump trajectory reader for common ``ITEM:`` dumps."""

from pathlib import Path
from typing import Iterable

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.trajectory import TrajectoryDataset, TrajectoryFrame, UnitCellFrame, trajectory_summary_text


def is_lammps_dump(path: str | Path) -> bool:
    text = Path(path).read_text(encoding="utf-8", errors="replace")[:2048]
    return "ITEM: TIMESTEP" in text and "ITEM: ATOMS" in text


def _symbol_from_row(columns: list[str], values: list[str]) -> str:
    for key in ("element", "type", "mol"):
        if key in columns:
            value = values[columns.index(key)]
            if key == "element":
                return value.capitalize()
            try:
                typ = int(float(value))
                common = {1: "C", 2: "H", 3: "O", 4: "N", 5: "S", 6: "P", 7: "Cl"}
                return common.get(typ, "C")
            except ValueError:
                return "C"
    return "C"


def _coord(columns: list[str], values: list[str], names: tuple[str, ...]) -> float:
    for name in names:
        if name in columns:
            return float(values[columns.index(name)])
    raise ValueError(f"LAMMPS dump lacks coordinate column among {names!r}")


def read_lammps_dump_dataset(path: str | Path) -> TrajectoryDataset:
    path = Path(path)
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    frames: list[TrajectoryFrame] = []
    i = 0
    while i < len(lines):
        if not lines[i].startswith("ITEM: TIMESTEP"):
            i += 1
            continue
        timestep = int(float(lines[i + 1].strip()))
        i += 2
        if i >= len(lines) or not lines[i].startswith("ITEM: NUMBER OF ATOMS"):
            raise ValueError("LAMMPS dump expected NUMBER OF ATOMS after TIMESTEP")
        n_atoms = int(float(lines[i + 1].strip()))
        i += 2
        cell = None
        if i < len(lines) and lines[i].startswith("ITEM: BOX BOUNDS"):
            bounds_header = lines[i]
            vals = []
            for k in range(3):
                vals.append([float(x) for x in lines[i + 1 + k].split()])
            i += 4
            xlo, xhi = vals[0][0], vals[0][1]
            ylo, yhi = vals[1][0], vals[1][1]
            zlo, zhi = vals[2][0], vals[2][1]
            xy = vals[0][2] if len(vals[0]) > 2 else 0.0
            xz = vals[1][2] if len(vals[1]) > 2 else 0.0
            yz = vals[2][2] if len(vals[2]) > 2 else 0.0
            cell = UnitCellFrame(xlo, xhi, ylo, yhi, zlo, zhi, xy, xz, yz)
        if i >= len(lines) or not lines[i].startswith("ITEM: ATOMS"):
            raise ValueError("LAMMPS dump expected ATOMS section")
        columns = lines[i].split()[2:]
        atoms: list[tuple[int, Atom]] = []
        for raw in lines[i + 1:i + 1 + n_atoms]:
            values = raw.split()
            if len(values) < len(columns):
                continue
            atom_id = int(float(values[columns.index("id")])) if "id" in columns else len(atoms) + 1
            sym = _symbol_from_row(columns, values)
            x = _coord(columns, values, ("x", "xu", "xs"))
            y = _coord(columns, values, ("y", "yu", "ys"))
            z = _coord(columns, values, ("z", "zu", "zs"))
            # Scale fractional dump columns when xs/ys/zs are used.
            if "xs" in columns and cell is not None:
                x = cell.xlo + x * (cell.xhi - cell.xlo)
            if "ys" in columns and cell is not None:
                y = cell.ylo + y * (cell.yhi - cell.ylo)
            if "zs" in columns and cell is not None:
                z = cell.zlo + z * (cell.zhi - cell.zlo)
            atoms.append((atom_id, Atom(sym, x, y, z)))
        atoms_sorted = [atom for _, atom in sorted(atoms, key=lambda item: item[0])]
        mol = Molecule(f"{path.name} frame {len(frames) + 1}", str(path), atoms=atoms_sorted, source_format="lammps_dump", read_only=True, metadata={"program": "LAMMPS", "program_id": "lammps"})
        frames.append(TrajectoryFrame(index=len(frames) + 1, molecule=mol, timestep=timestep, cell=cell))
        i += 1 + n_atoms
    if not frames:
        raise ValueError("LAMMPS dump did not contain any frames")
    dataset = TrajectoryDataset(program="LAMMPS", source_path=str(path), frames=tuple(frames), title=path.name)
    for mol in dataset.to_molecules():
        mol.metadata.setdefault("calculation_result_summary", trajectory_summary_text(dataset))
    return dataset


def read_lammps_dump_all(path: str | Path) -> list[Molecule]:
    return read_lammps_dump_dataset(path).to_molecules()
