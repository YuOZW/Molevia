from __future__ import annotations

"""Program-neutral trajectory and time-series models.

These dataclasses are intentionally Qt/VTK-free.  They are shared by xTB MD,
LAMMPS dump/log readers, and the stage-16 result dashboard models.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Molecule


@dataclass(frozen=True)
class UnitCellFrame:
    xlo: float
    xhi: float
    ylo: float
    yhi: float
    zlo: float
    zhi: float
    xy: float = 0.0
    xz: float = 0.0
    yz: float = 0.0

    @property
    def lengths(self) -> tuple[float, float, float]:
        return (self.xhi - self.xlo, self.yhi - self.ylo, self.zhi - self.zlo)

    def to_dict(self) -> dict[str, float]:
        return {
            "xlo": self.xlo,
            "xhi": self.xhi,
            "ylo": self.ylo,
            "yhi": self.yhi,
            "zlo": self.zlo,
            "zhi": self.zhi,
            "xy": self.xy,
            "xz": self.xz,
            "yz": self.yz,
        }


@dataclass(frozen=True)
class TrajectoryFrame:
    index: int
    molecule: Molecule
    timestep: int | None = None
    time_ps: float | None = None
    cell: UnitCellFrame | None = None
    properties: Mapping[str, Any] = field(default_factory=dict)

    def to_metadata(self, total_frames: int) -> dict[str, Any]:
        return {
            "trajectory_frame_index": self.index,
            "trajectory_frame_count": total_frames,
            "trajectory_timestep": self.timestep,
            "trajectory_time_ps": self.time_ps,
            "trajectory_cell": None if self.cell is None else self.cell.to_dict(),
            "trajectory_properties": dict(self.properties),
        }


@dataclass(frozen=True)
class ThermoPoint:
    step: int
    values: Mapping[str, float]


@dataclass(frozen=True)
class ThermoSeries:
    columns: tuple[str, ...]
    points: tuple[ThermoPoint, ...]
    source_path: str = ""

    def column_values(self, column: str) -> list[float]:
        return [float(point.values[column]) for point in self.points if column in point.values]

    def to_table(self) -> list[dict[str, float]]:
        rows: list[dict[str, float]] = []
        for point in self.points:
            row = {"Step": float(point.step)}
            row.update({str(k): float(v) for k, v in point.values.items()})
            rows.append(row)
        return rows

    def to_metadata(self) -> dict[str, Any]:
        return {
            "source_path": self.source_path,
            "columns": list(self.columns),
            "rows": self.to_table(),
            "point_count": len(self.points),
        }


@dataclass(frozen=True)
class TrajectoryDataset:
    program: str
    source_path: str
    frames: tuple[TrajectoryFrame, ...] = ()
    thermo: ThermoSeries | None = None
    title: str = ""
    messages: tuple[str, ...] = ()

    @property
    def frame_count(self) -> int:
        return len(self.frames)

    def to_metadata(self) -> dict[str, Any]:
        return {
            "program": self.program,
            "source_path": self.source_path,
            "file_name": Path(self.source_path).name,
            "title": self.title,
            "frame_count": len(self.frames),
            "thermo": None if self.thermo is None else self.thermo.to_metadata(),
            "messages": list(self.messages),
        }

    def to_molecules(self) -> list[Molecule]:
        total = len(self.frames)
        mols: list[Molecule] = []
        for frame in self.frames:
            mol = frame.molecule
            mol.metadata.update(frame.to_metadata(total))
            mol.metadata["trajectory_result"] = self.to_metadata()
            mol.metadata.setdefault("program", self.program)
            mol.metadata.setdefault("program_id", self.program.lower())
            mol.metadata.setdefault("tree_kind", "trajectory_frame")
            mol.metadata.setdefault("frame_index", frame.index)
            mol.metadata.setdefault("frame_count", total)
            mol.metadata.setdefault("file_path", self.source_path)
            mol.read_only = True
            annotate_document_kind(mol, DocumentKind.CALCULATION)
            mols.append(mol)
        return mols


def trajectory_summary_text(dataset: TrajectoryDataset) -> str:
    lines = [f"Program: {dataset.program}", f"File: {Path(dataset.source_path).name}"]
    if dataset.frame_count:
        lines.append(f"Trajectory frames: {dataset.frame_count}")
    if dataset.thermo is not None:
        lines.append(f"Thermo points: {len(dataset.thermo.points)}")
        lines.append(f"Thermo columns: {', '.join(dataset.thermo.columns)}")
    if dataset.messages:
        lines.append("")
        lines.extend(f"- {msg}" for msg in dataset.messages)
    return "\n".join(lines).rstrip() + "\n"
