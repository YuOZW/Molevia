from __future__ import annotations

"""JSON profile helpers for reusable calculation setup defaults."""

from dataclasses import asdict, dataclass, field
from enum import Enum
import json
from pathlib import Path
from typing import Any

from molecule_editor.core.calculation_input import CalculationInput

PROFILE_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class CalculationProfile:
    name: str
    program: str
    charge: int = 0
    multiplicity: int = 1
    settings: dict[str, Any] = field(default_factory=dict)
    schema_version: int = PROFILE_SCHEMA_VERSION


def _json_ready(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(k): _json_ready(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_ready(v) for v in value]
    return value


def profile_from_calculation_input(calc: CalculationInput, *, name: str | None = None, include_coordinates: bool = False) -> CalculationProfile:
    data = _json_ready(asdict(calc))
    if not include_coordinates:
        data["coordinates"] = []
        data["title"] = "molecule"
    return CalculationProfile(
        name=name or f"{calc.program.value} profile",
        program=calc.program.value,
        charge=calc.charge,
        multiplicity=calc.multiplicity,
        settings=data,
    )


def save_calculation_profile(profile: CalculationProfile, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(profile), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def load_calculation_profile(path: str | Path) -> CalculationProfile:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    version = int(data.get("schema_version", 0))
    if version != PROFILE_SCHEMA_VERSION:
        raise ValueError(f"Unsupported calculation profile schema version: {version}")
    return CalculationProfile(
        name=str(data.get("name", "profile")),
        program=str(data.get("program", "Gaussian")),
        charge=int(data.get("charge", 0)),
        multiplicity=int(data.get("multiplicity", 1)),
        settings=dict(data.get("settings", {})),
        schema_version=version,
    )
