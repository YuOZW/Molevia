from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class EnergyPoint:
    """One structure/frame on an optimization, IRC, or scan energy profile."""

    step: float
    energy_hartree: float
    label: str = ""
    job_index: Optional[int] = None
    frame_index: Optional[int] = None
    molecule: Any = None


@dataclass(frozen=True)
class ConvergenceMetric:
    """One Gaussian convergence metric recorded for one geometry step."""

    step: int
    name: str
    value: float
    threshold: Optional[float] = None
    ok: Optional[bool] = None


@dataclass(frozen=True)
class FrequencyMode:
    index: int
    frequency_cm1: float
    ir_intensity: Optional[float] = None
    raman_activity: Optional[float] = None
    reduced_mass: Optional[float] = None
    force_constant: Optional[float] = None
    displacements: Tuple[Tuple[float, float, float], ...] = ()
    summary: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExcitedState:
    index: int
    energy_ev: float
    wavelength_nm: Optional[float] = None
    oscillator_strength: Optional[float] = None
    summary: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SpectrumPoint:
    x: float
    y: float
    source_index: Optional[int] = None


@dataclass(frozen=True)
class TableColumn:
    key: str
    title: str


@dataclass(frozen=True)
class TableData:
    title: str
    columns: Tuple[TableColumn, ...]
    rows: Tuple[Dict[str, Any], ...]


@dataclass(frozen=True)
class GaussianAnalysisSummary:
    program: str = "Gaussian"
    job_count: int = 0
    energy_points: Tuple[EnergyPoint, ...] = ()
    frequencies: Tuple[FrequencyMode, ...] = ()
    excited_states: Tuple[ExcitedState, ...] = ()
    tables: Tuple[TableData, ...] = ()
