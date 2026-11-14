from __future__ import annotations

"""LAMMPS thermo-log parser."""

from pathlib import Path

from molecule_editor.core.calculation_results import CalculationResults, attach_results_to_frames
from molecule_editor.core.models import Molecule
from molecule_editor.core.trajectory import ThermoPoint, ThermoSeries


def is_lammps_log(path: str | Path) -> bool:
    text = Path(path).read_text(encoding="utf-8", errors="replace")[:8192]
    low = text.lower()
    return "lammps" in low or "loop time of" in low or "step temp" in low


def parse_lammps_log(path: str | Path) -> ThermoSeries:
    path = Path(path)
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    columns: tuple[str, ...] = ()
    points: list[ThermoPoint] = []
    in_table = False
    for line in lines:
        parts = line.split()
        if not parts:
            if in_table:
                in_table = False
            continue
        if parts[0] == "Step" and len(parts) >= 2:
            columns = tuple(parts)
            in_table = True
            continue
        if in_table:
            try:
                values = [float(p) for p in parts[:len(columns)]]
            except ValueError:
                in_table = False
                continue
            if len(values) != len(columns):
                continue
            step = int(values[0])
            points.append(ThermoPoint(step, {columns[i]: values[i] for i in range(1, len(columns))}))
    return ThermoSeries(columns=columns, points=tuple(points), source_path=str(path))


def read_lammps_log_results(path: str | Path) -> CalculationResults:
    path = Path(path)
    thermo = parse_lammps_log(path)
    mol = Molecule(path.name, str(path), atoms=[], source_format="lammps_log", read_only=True, metadata={"program": "LAMMPS", "program_id": "lammps", "thermo": thermo.to_metadata()})
    messages = (f"LAMMPS thermo log with {len(thermo.points)} points.",)
    return CalculationResults(program="LAMMPS", source_path=str(path), title=path.name, structures=(mol,), messages=messages, raw={"thermo": thermo.to_metadata(), "reader": "lammps_log"})


def read_lammps_log_all(path: str | Path) -> list[Molecule]:
    return attach_results_to_frames(read_lammps_log_results(path))
