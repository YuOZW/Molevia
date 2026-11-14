from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np

from molecule_editor.native import backend_summary, call_stats, reset_call_stats, status


def _esp_python(coords: np.ndarray, charges: np.ndarray, points: np.ndarray, softening: float, dielectric: float, scale: float) -> np.ndarray:
    values = np.zeros(points.shape[0], dtype=np.float64)
    eps2 = softening * softening
    for q, xyz in zip(charges, coords):
        if abs(float(q)) < 1.0e-15:
            continue
        diff = points - xyz[None, :]
        r = np.sqrt(np.sum(diff * diff, axis=1) + eps2)
        values += float(q) / (dielectric * r)
    return values * scale




def _regular_grid_points(origin: np.ndarray, axes: np.ndarray, dimensions: np.ndarray) -> np.ndarray:
    nx, ny, nz = [int(v) for v in dimensions]
    xs = np.arange(nx, dtype=np.float64)
    ys = np.arange(ny, dtype=np.float64)
    zs = np.arange(nz, dtype=np.float64)
    xg, yg, zg = np.meshgrid(xs, ys, zs, indexing="ij")
    return (
        origin[None, :]
        + xg.ravel(order="C")[:, None] * axes[0][None, :]
        + yg.ravel(order="C")[:, None] * axes[1][None, :]
        + zg.ravel(order="C")[:, None] * axes[2][None, :]
    )

def benchmark_esp() -> dict[str, object]:
    st = status()
    if not st.available:
        return {"available": False, "reason": st.import_error or "native extension unavailable"}
    native = __import__("molecule_editor._molevia_native", fromlist=["dummy"])
    rng = np.random.default_rng(20260530)
    coords = rng.normal(size=(80, 3)).astype(np.float64)
    charges = rng.normal(size=80).astype(np.float64)
    origin = np.array([-4.0, -3.0, -2.0], dtype=np.float64)
    axes = np.array([[0.18, 0.00, 0.00], [0.00, 0.20, 0.00], [0.00, 0.00, 0.22]], dtype=np.float64)
    dimensions = np.array([40, 30, 20], dtype=np.int64)
    points = _regular_grid_points(origin, axes, dimensions)
    softening = 0.2
    dielectric = 1.0
    scale = 1.0
    # Warm-up both point-list and regular-grid kernels.
    native.esp_point_charges(coords, charges, points[:64], softening, dielectric, scale)
    native.esp_point_charges_grid(coords, charges, origin, axes, dimensions, softening, dielectric, scale)
    t0 = time.perf_counter()
    expected = _esp_python(coords, charges, points, softening, dielectric, scale)
    python_s = time.perf_counter() - t0
    t1 = time.perf_counter()
    actual_points = native.esp_point_charges(coords, charges, points, softening, dielectric, scale)
    native_points_s = time.perf_counter() - t1
    t2 = time.perf_counter()
    actual_grid = native.esp_point_charges_grid(coords, charges, origin, axes, dimensions, softening, dielectric, scale)
    native_grid_s = time.perf_counter() - t2
    return {
        "available": True,
        "kernel": "esp_point_charges_grid",
        "points": int(points.shape[0]),
        "atoms": int(coords.shape[0]),
        "python_seconds": python_s,
        "native_point_list_seconds": native_points_s,
        "native_grid_seconds": native_grid_s,
        "point_list_speedup": python_s / native_points_s if native_points_s > 0 else None,
        "grid_speedup": python_s / native_grid_s if native_grid_s > 0 else None,
        "point_list_max_abs_error": float(np.max(np.abs(actual_points - expected))),
        "grid_max_abs_error": float(np.max(np.abs(actual_grid - expected))),
    }



def _python_molecule_pairs(positions: np.ndarray, radii: np.ndarray, scale: float = 1.25, margin: float = 0.10, min_distance: float = 0.35) -> np.ndarray:
    out: list[tuple[int, int]] = []
    min2 = min_distance * min_distance
    n = positions.shape[0]
    for i in range(n):
        for j in range(i + 1, n):
            d2 = float(np.sum((positions[i] - positions[j]) ** 2))
            cutoff = scale * (float(radii[i]) + float(radii[j])) + margin
            if d2 > min2 and d2 < cutoff * cutoff:
                out.append((i, j))
    return np.asarray(out, dtype=np.int64).reshape((-1, 2))


def benchmark_molecule_bonds() -> dict[str, object]:
    st = status()
    if not st.available:
        return {"available": False, "reason": st.import_error or "native extension unavailable"}
    native = __import__("molecule_editor._molevia_native", fromlist=["dummy"])
    if not callable(getattr(native, "infer_molecule_bonds", None)):
        return {"available": False, "reason": "infer_molecule_bonds kernel is not registered"}
    rng = np.random.default_rng(20260705)
    n_atoms = 900
    positions = rng.uniform(-15.0, 15.0, size=(n_atoms, 3)).astype(np.float64)
    for i in range(0, min(n_atoms - 1, 200), 2):
        positions[i + 1] = positions[i] + np.array([1.35, 0.0, 0.0])
    radii = np.full(n_atoms, 0.76, dtype=np.float64)
    max_cutoff = float(1.25 * (2.0 * float(np.max(radii))) + 0.10)
    native.infer_molecule_bonds(positions, radii, max_cutoff, 1.25, 0.10, 0.35)
    t0 = time.perf_counter()
    expected = _python_molecule_pairs(positions, radii)
    python_s = time.perf_counter() - t0
    t1 = time.perf_counter()
    actual = native.infer_molecule_bonds(positions, radii, max_cutoff, 1.25, 0.10, 0.35)
    native_s = time.perf_counter() - t1
    expected_pairs = {tuple(map(int, row)) for row in expected.tolist()}
    actual_pairs = {tuple(map(int, row)) for row in np.asarray(actual, dtype=np.int64).reshape((-1, 2)).tolist()}
    return {
        "available": True,
        "kernel": "infer_molecule_bonds",
        "atoms": int(n_atoms),
        "python_seconds": python_s,
        "native_seconds": native_s,
        "speedup": python_s / native_s if native_s > 0 else None,
        "python_pairs": len(expected_pairs),
        "native_pairs": len(actual_pairs),
        "pair_sets_match": expected_pairs == actual_pairs,
    }


def _python_covalent_pairs(positions: np.ndarray, radii: np.ndarray, elements: np.ndarray, assembly: np.ndarray, group: np.ndarray, max_cutoff: float = 2.35, min_distance: float = 0.25) -> np.ndarray:
    out: list[tuple[int, int]] = []
    max2 = max_cutoff * max_cutoff
    min2 = min_distance * min_distance
    n = positions.shape[0]
    for i in range(n):
        for j in range(i + 1, n):
            if assembly[i] > 0 and assembly[i] == assembly[j] and group[i] > 0 and group[j] > 0 and group[i] != group[j]:
                continue
            d2 = float(np.sum((positions[i] - positions[j]) ** 2))
            if d2 < min2 or d2 > max2:
                continue
            scale = 1.16 if (elements[i] or elements[j]) else 1.22
            cutoff = scale * (radii[i] + radii[j]) + 0.08
            if d2 <= cutoff * cutoff:
                out.append((i, j))
    return np.asarray(out, dtype=np.int64).reshape((-1, 2))


def benchmark_crystal_bonds() -> dict[str, object]:
    st = status()
    if not st.available:
        return {"available": False, "reason": st.import_error or "native extension unavailable"}
    native = __import__("molecule_editor._molevia_native", fromlist=["dummy"])
    rng = np.random.default_rng(20260531)
    n_atoms = 900
    positions = rng.uniform(-15.0, 15.0, size=(n_atoms, 3)).astype(np.float64)
    # Add a short covalent-like chain so the benchmark has real positives.
    for i in range(0, min(n_atoms - 1, 200), 2):
        positions[i + 1] = positions[i] + np.array([1.35, 0.0, 0.0])
    radii = np.full(n_atoms, 0.76, dtype=np.float64)
    hydrogen = np.zeros(n_atoms, dtype=np.int64)
    assembly = np.zeros(n_atoms, dtype=np.int64)
    group = np.zeros(n_atoms, dtype=np.int64)
    excluded = np.empty((0, 2), dtype=np.int64)
    native.infer_covalent_display_bonds(positions, radii, hydrogen, assembly, group, excluded, 2.35, 0.25)
    t0 = time.perf_counter()
    expected = _python_covalent_pairs(positions, radii, hydrogen, assembly, group)
    python_s = time.perf_counter() - t0
    t1 = time.perf_counter()
    actual = native.infer_covalent_display_bonds(positions, radii, hydrogen, assembly, group, excluded, 2.35, 0.25)
    native_s = time.perf_counter() - t1
    expected_pairs = {tuple(map(int, row)) for row in expected.tolist()}
    actual_pairs = {tuple(map(int, row)) for row in np.asarray(actual, dtype=np.int64).reshape((-1, 2)).tolist()}
    return {
        "available": True,
        "kernel": "infer_covalent_display_bonds",
        "atoms": int(n_atoms),
        "python_seconds": python_s,
        "native_seconds": native_s,
        "speedup": python_s / native_s if native_s > 0 else None,
        "python_pairs": len(expected_pairs),
        "native_pairs": len(actual_pairs),
        "pair_sets_match": expected_pairs == actual_pairs,
    }


def benchmark_interactions() -> dict[str, object]:
    st = status()
    if not st.available:
        return {"available": False, "reason": st.import_error or "native extension unavailable"}
    native = __import__("molecule_editor._molevia_native", fromlist=["dummy"])
    positions = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [2.55, 0.0, 0.0],
            [0.0, 3.0, 0.0],
            [1.8, 3.0, 0.0],
            [4.7, 3.0, 0.0],
        ],
        dtype=np.float64,
    )
    hydrogen = native.hydrogen_bonds(
        positions,
        np.array([[0, 1]], dtype=np.int64),
        np.array([2], dtype=np.int64),
        np.array([[0, 1], [3, 4]], dtype=np.int64),
        np.array([0, 0, 1, 2, 2, 3], dtype=np.int64),
        10,
    )
    halogen = native.halogen_bonds(
        positions,
        np.array([[3, 4]], dtype=np.int64),
        np.array([5], dtype=np.int64),
        np.array([1.55, 1.20, 1.52, 1.70, 1.75, 1.52], dtype=np.float64),
        np.array([[0, 1], [3, 4]], dtype=np.int64),
        10,
    )
    return {
        "available": True,
        "hydrogen_bonds_records": int(np.asarray(hydrogen).reshape((-1, 7)).shape[0]),
        "halogen_bonds_records": int(np.asarray(halogen).reshape((-1, 6)).shape[0]),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Molevia's optional C++ native acceleration module.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    parser.add_argument("--require", action="store_true", help="Return nonzero if the native extension is unavailable.")
    parser.add_argument("--benchmark", action="store_true", help="Run a small ESP native-vs-Python benchmark.")
    args = parser.parse_args(argv)

    reset_call_stats()
    st = status(refresh=True)
    payload: dict[str, object] = {"status": st.to_dict(), "backend": backend_summary(st)}
    if args.benchmark:
        payload["benchmark"] = {"esp": benchmark_esp(), "molecule_bonds": benchmark_molecule_bonds(), "crystal_bonds": benchmark_crystal_bonds(), "interactions": benchmark_interactions()}
    payload["call_stats"] = call_stats()

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"backend: {backend_summary(st)}")
        print(f"native available: {st.available}")
        if st.disabled:
            print("native disabled: yes")
        if st.module_path:
            print(f"module path: {st.module_path}")
        if st.import_error:
            print(f"import note: {st.import_error}")
        if st.info:
            functions = st.info.get("functions", [])
            print(f"native functions: {', '.join(str(x) for x in functions)}")
            print(f"compiled: {st.info.get('compiled_date', '?')} {st.info.get('compiled_time', '?')}")
        if args.benchmark:
            print(json.dumps(payload.get("benchmark", {}), ensure_ascii=False, indent=2, sort_keys=True))

    if args.require and not st.available:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
