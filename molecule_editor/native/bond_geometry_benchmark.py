from __future__ import annotations

"""Deterministic native/Python benchmark inputs for explicit bond geometry."""

from dataclasses import dataclass
import hashlib
import statistics
import time
from typing import Callable

import numpy as np

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.native import call_stats, record_native_call, reset_call_stats, status
from molecule_editor.native.bond_geometry import build_bond_geometry_native


@dataclass(frozen=True)
class SyntheticBondGeometryFixture:
    positions: np.ndarray
    pairs: np.ndarray
    orders: np.ndarray
    aromatic_offsets: np.ndarray

    @property
    def bond_count(self) -> int:
        return int(self.pairs.shape[0])

    @property
    def atom_count(self) -> int:
        return int(self.positions.shape[0])

    def to_molecule(self) -> Molecule:
        atoms = [Atom("C", float(x), float(y), float(z)) for x, y, z in self.positions]
        bonds = [Bond(int(i), int(j), int(order)) for (i, j), order in zip(self.pairs, self.orders)]
        return Molecule(
            "native_bond_geometry_benchmark",
            "",
            atoms,
            bonds,
            metadata={"benchmark_fixture": "native_bond_geometry", "bond_count": self.bond_count},
        )


def build_synthetic_fixture(bond_count: int = 20_000) -> SyntheticBondGeometryFixture:
    """Return a 10k-50k-bond deterministic explicit-order workload.

    Each bond owns two atoms, keeping topology preparation predictable while the
    order sequence exercises single, double, triple, and aromatic/dotted output.
    Aromatic offsets are precomputed so the kernel benchmark measures geometry
    expansion rather than chemical-side selection.
    """

    count = int(bond_count)
    if count <= 0:
        raise ValueError("bond_count must be positive")
    indices = np.arange(count, dtype=np.int64)
    pairs = np.empty((count, 2), dtype=np.int64)
    pairs[:, 0] = 2 * indices
    pairs[:, 1] = 2 * indices + 1
    orders = np.ascontiguousarray((indices % 4) + 1, dtype=np.int64)

    columns = 250
    base_x = (indices % columns).astype(np.float64) * 3.2
    base_y = (indices // columns).astype(np.float64) * 3.2
    base_z = ((indices // (columns * columns)) % 8).astype(np.float64) * 3.2
    positions = np.empty((count * 2, 3), dtype=np.float64)
    positions[0::2, 0] = base_x
    positions[0::2, 1] = base_y
    positions[0::2, 2] = base_z
    positions[1::2] = positions[0::2]
    positions[1::2, 0] += 1.40

    offsets = np.zeros((count, 3), dtype=np.float64)
    offsets[orders == 4, 1] = 0.045
    return SyntheticBondGeometryFixture(
        positions=np.ascontiguousarray(positions),
        pairs=np.ascontiguousarray(pairs),
        orders=orders,
        aromatic_offsets=np.ascontiguousarray(offsets),
    )


def _digest(points: np.ndarray, cells: np.ndarray) -> str:
    digest = hashlib.sha256()
    quantized = np.ascontiguousarray(np.round(np.asarray(points, dtype=np.float64), 5), dtype=np.float32)
    digest.update(quantized.view(np.uint8))
    digest.update(np.ascontiguousarray(cells).view(np.uint8))
    return digest.hexdigest()


def _median_timing(callback: Callable[[], tuple[np.ndarray, np.ndarray]], *, warmups: int, repetitions: int):
    for _ in range(max(0, int(warmups))):
        callback()
    durations: list[float] = []
    result: tuple[np.ndarray, np.ndarray] | None = None
    for _ in range(max(1, int(repetitions))):
        started = time.perf_counter()
        result = callback()
        durations.append(time.perf_counter() - started)
    assert result is not None
    return result, durations


def run_backend_case(
    *,
    backend: str,
    bond_count: int = 20_000,
    warmups: int = 1,
    repetitions: int = 3,
    renderer_probe: bool = True,
) -> dict[str, object]:
    """Run one in-process backend case; subprocess orchestration lives in tools/."""

    fixture = build_synthetic_fixture(bond_count)
    reset_call_stats()
    native_status = status(refresh=True)

    if backend == "native":
        if not native_status.available:
            return {
                "available": False,
                "backend": backend,
                "reason": native_status.import_error or "native extension unavailable",
                "bond_count": fixture.bond_count,
            }

        def callback() -> tuple[np.ndarray, np.ndarray]:
            result = build_bond_geometry_native(
                fixture.positions,
                fixture.pairs,
                fixture.orders,
                display_mode="Line",
                explicit_orders=True,
                aromatic_offsets=fixture.aromatic_offsets,
            )
            if result is None:
                raise RuntimeError("native build_bond_geometry unexpectedly fell back")
            return result

    elif backend == "python_fallback":
        from molecule_editor.rendering.bonds import _make_bond_geometry_arrays_python_from_inputs

        def callback() -> tuple[np.ndarray, np.ndarray]:
            # The subprocess sets MOLEVIA_DISABLE_NATIVE=1. This direct reference
            # isolates the same array expansion performed after renderer fallback.
            record_native_call("build_bond_geometry", "fallback")
            return _make_bond_geometry_arrays_python_from_inputs(
                fixture.positions,
                fixture.pairs,
                fixture.orders,
                fixture.aromatic_offsets,
                display_mode="Line",
                explicit_orders=True,
            )

    else:
        raise ValueError(f"unknown backend: {backend}")

    (points, cells), durations = _median_timing(callback, warmups=warmups, repetitions=repetitions)
    renderer_stats: dict[str, object] = {}
    if renderer_probe:
        from molecule_editor.rendering.bonds import _make_bond_geometry_arrays

        reset_call_stats()
        probe_points, probe_cells = _make_bond_geometry_arrays(fixture.to_molecule(), "Line", "Explicit")
        renderer_stats = {
            "segment_count": int(probe_cells.shape[0]),
            "point_count": int(probe_points.shape[0]),
            "call_stats": call_stats(),
        }

    return {
        "available": True,
        "backend": backend,
        "native_disabled": bool(native_status.disabled),
        "native_module_path": native_status.module_path,
        "bond_count": fixture.bond_count,
        "atom_count": fixture.atom_count,
        "warmups": max(0, int(warmups)),
        "repetitions": max(1, int(repetitions)),
        "seconds": durations,
        "seconds_median": statistics.median(durations),
        "seconds_min": min(durations),
        "seconds_max": max(durations),
        "segment_count": int(cells.shape[0]),
        "point_count": int(points.shape[0]),
        "geometry_digest": _digest(points, cells),
        "call_stats": call_stats() if not renderer_stats else renderer_stats.get("call_stats", {}),
        "renderer_probe": renderer_stats,
    }


__all__ = [
    "SyntheticBondGeometryFixture",
    "build_synthetic_fixture",
    "run_backend_case",
]
