from __future__ import annotations

"""Non-GUI thermo-series selection helpers for the future plot panel."""

from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class ThermoPlotModel:
    columns: tuple[str, ...]
    rows: tuple[dict[str, float], ...]

    @classmethod
    def from_metadata(cls, metadata: Mapping[str, Any]) -> "ThermoPlotModel":
        thermo = metadata.get("thermo") or {}
        if not isinstance(thermo, Mapping):
            thermo = {}
        columns = tuple(str(c) for c in thermo.get("columns", ()))
        rows = tuple(dict(row) for row in thermo.get("rows", ()) if isinstance(row, Mapping))
        return cls(columns, rows)

    def series(self, column: str) -> tuple[tuple[float, float], ...]:
        result: list[tuple[float, float]] = []
        for row in self.rows:
            if "Step" in row and column in row:
                result.append((float(row["Step"]), float(row[column])))
        return tuple(result)
