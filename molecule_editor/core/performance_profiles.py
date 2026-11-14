from __future__ import annotations

"""Performance-regression case definitions.

These helpers do not enforce absolute timings by themselves.  They provide a
single place to document lightweight CI smoke workloads and heavier manual
workloads so tests, release notes, and developers use the same thresholds and
environment gates.
"""

from dataclasses import asdict, dataclass
import os
from typing import Iterable


@dataclass(frozen=True)
class PerformanceCase:
    case_id: str
    description: str
    workload: str
    ci_size: int
    heavy_size: int
    metric: str
    soft_limit_seconds: float | None = None
    soft_limit_mebibytes: float | None = None
    heavy_env_var: str = "MOLEVIA_RUN_HEAVY_PERF"

    def active_size(self, *, heavy: bool | None = None) -> int:
        if heavy is None:
            heavy = heavy_performance_enabled(self.heavy_env_var)
        return int(self.heavy_size if heavy else self.ci_size)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def heavy_performance_enabled(env_var: str = "MOLEVIA_RUN_HEAVY_PERF") -> bool:
    return os.environ.get(env_var, "").strip().lower() in {"1", "true", "yes", "on"}


def builtin_performance_cases() -> dict[str, PerformanceCase]:
    return {
        "synthetic_xyz_load": PerformanceCase(
            "synthetic_xyz_load",
            "Synthetic XYZ structure loading without bond-inference explosion.",
            "atoms",
            ci_size=2_000,
            heavy_size=10_000,
            metric="load_seconds",
            soft_limit_seconds=10.0,
        ),
        "lammps_dump_preview": PerformanceCase(
            "lammps_dump_preview",
            "LAMMPS dump trajectory preview workload.",
            "frames",
            ci_size=50,
            heavy_size=1_000,
            metric="frames_loaded",
            soft_limit_seconds=20.0,
        ),
        "volume_grid_memory": PerformanceCase(
            "volume_grid_memory",
            "VolumeGrid memory-estimate workload.",
            "grid_edge",
            ci_size=64,
            heavy_size=128,
            metric="estimated_bytes",
            soft_limit_mebibytes=768.0,
        ),
        "remote_dashboard_refresh": PerformanceCase(
            "remote_dashboard_refresh",
            "Mock remote dashboard refresh workload.",
            "jobs",
            ci_size=25,
            heavy_size=100,
            metric="rows_refreshed",
            soft_limit_seconds=5.0,
        ),
        "large_crystal_packing_render": PerformanceCase(
            "large_crystal_packing_render",
            "Large crystal packing render-quality and cache workload.",
            "display_atoms",
            ci_size=1_500,
            heavy_size=25_000,
            metric="atoms_rendered",
            soft_limit_seconds=15.0,
            soft_limit_mebibytes=768.0,
        ),
        "large_trajectory_playback": PerformanceCase(
            "large_trajectory_playback",
            "Large trajectory frame-switching and playback workload.",
            "frames",
            ci_size=120,
            heavy_size=2_000,
            metric="frames_rendered",
            soft_limit_seconds=20.0,
            soft_limit_mebibytes=512.0,
        ),
    }


def performance_case(case_id: str) -> PerformanceCase:
    cases = builtin_performance_cases()
    try:
        return cases[case_id]
    except KeyError as exc:
        raise KeyError(f"Unknown Molevia performance case: {case_id}") from exc


def performance_manifest() -> list[dict[str, object]]:
    return [case.to_dict() for case in builtin_performance_cases().values()]
