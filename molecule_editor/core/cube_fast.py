from __future__ import annotations

"""Fast Gaussian cube header/scalar parsing helpers.

This module is intentionally free of VTK/Qt imports so cube headers and scalar
arrays can be tested and used in lightweight environments.  Rendering code can
convert the returned :class:`VolumeGrid` to vtkImageData when a volume is
actually displayed.

Gaussian multi-orbital cube files use a negative ``NATOMS`` value and place a
``DSET_IDS`` record immediately after the atom block.  Data values for those
identifiers are interleaved at every voxel.  Molevia historically used negative
``NATOMS`` as a private Angstrom marker when writing single-dataset cubes.  The
parser therefore recognizes a standards-style ``DSET_IDS`` record first and
falls back to the legacy Molevia Angstrom interpretation only when that record
is absent.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import TextIO, Tuple

import numpy as np

from molecule_editor.config.constants import BOHR_TO_ANGSTROM
from molecule_editor.core.performance import perf_span
from molecule_editor.core.volumetric import VolumeGrid


Vec3 = Tuple[float, float, float]


@dataclass(frozen=True)
class CubeAtomRecord:
    atomic_number: int
    charge: float
    x: float
    y: float
    z: float


@dataclass(frozen=True)
class CubeHeader:
    title: str
    comment: str
    n_atoms_raw: int
    origin: Vec3
    dimensions: Tuple[int, int, int]
    axes: Tuple[Vec3, Vec3, Vec3]
    spacing: Vec3
    atoms: Tuple[CubeAtomRecord, ...]
    values_per_voxel: int = 1
    dataset_ids: Tuple[int, ...] = ()
    coordinate_units: str = "bohr"

    @property
    def n_atoms(self) -> int:
        return abs(int(self.n_atoms_raw))

    @property
    def voxel_count(self) -> int:
        nx, ny, nz = self.dimensions
        return int(nx * ny * nz)

    @property
    def expected_value_count(self) -> int:
        return int(self.voxel_count * max(1, int(self.values_per_voxel)))


def _read_required_line(handle: TextIO, *, path: str, line_no: int) -> str:
    line = handle.readline()
    if line == "":
        raise ValueError(f"Cube file is too short at line {line_no}: {path}")
    return line.rstrip("\n\r")


def _try_parse_int_tokens(line: str) -> list[int] | None:
    parts = line.split()
    if not parts:
        return None
    values: list[int] = []
    for token in parts:
        try:
            # Dataset identifiers are integer records.  Do not accept scalar
            # forms such as 1.0E-01, otherwise a legacy scalar line could be
            # mistaken for DSET_IDS.
            if any(ch in token for ch in ".eEdD"):
                return None
            values.append(int(token, 10))
        except ValueError:
            return None
    return values


def _read_dataset_ids_if_present(handle: TextIO, *, path: str) -> Tuple[int, ...]:
    """Consume and return a negative-NATOMS DSET_IDS record when present.

    The Gaussian formatted record can wrap across multiple lines.  If the next
    line is not an integer dataset record, the stream is rewound so the line
    remains part of scalar data.  This rewind is what preserves compatibility
    with historical Molevia cubes that used negative NATOMS without DSET_IDS.
    """

    try:
        start_pos = handle.tell()
    except (AttributeError, OSError):
        start_pos = None

    first_line = handle.readline()
    if first_line == "":
        return ()
    first_values = _try_parse_int_tokens(first_line)
    if not first_values or first_values[0] <= 0:
        if start_pos is not None:
            handle.seek(start_pos)
            return ()
        raise ValueError(f"Negative-NATOMS cube is missing a valid dataset-id record: {path}")

    dataset_count = int(first_values[0])
    ids = list(first_values[1:])
    while len(ids) < dataset_count:
        continuation = handle.readline()
        if continuation == "":
            if start_pos is not None:
                handle.seek(start_pos)
                return ()
            raise ValueError(f"Cube dataset-id record is incomplete: expected {dataset_count}, got {len(ids)}")
        continuation_values = _try_parse_int_tokens(continuation)
        if continuation_values is None:
            if start_pos is not None:
                handle.seek(start_pos)
                return ()
            raise ValueError(f"Cube dataset-id record contains a non-integer value: {path}")
        ids.extend(continuation_values)

    if len(ids) != dataset_count:
        # A standards-style DSET_IDS record contains exactly count identifiers.
        # Treat an overfull integer line as scalar payload for legacy safety.
        if start_pos is not None:
            handle.seek(start_pos)
            return ()
        raise ValueError(f"Cube dataset-id record has extra identifiers: expected {dataset_count}, got {len(ids)}")
    return tuple(int(value) for value in ids)


def parse_cube_header_stream(handle: TextIO, *, path: str = "", allow_oblique: bool = False) -> CubeHeader:
    """Read a cube header, atom block, and optional multi-dataset ID record."""
    with perf_span("core.cube.parse_header_stream", path=str(path)):
        title = _read_required_line(handle, path=path, line_no=1)
        comment = _read_required_line(handle, path=path, line_no=2)
        header_line = _read_required_line(handle, path=path, line_no=3)
        header = header_line.split()
        if len(header) < 4:
            raise ValueError("Invalid cube atom-count/origin line")
        try:
            n_atoms_raw = int(float(header[0]))
            n_atoms = abs(n_atoms_raw)
            raw_origin = tuple(float(x) for x in header[1:4])
            nval = int(float(header[4])) if len(header) >= 5 else 1
        except ValueError as exc:
            raise ValueError(f"Invalid cube atom-count/origin line: {header_line!r}") from exc
        if nval <= 0:
            raise ValueError("Cube values-per-voxel count must be positive")

        dims: list[int] = []
        raw_axes: list[Vec3] = []
        canonical = np.eye(3, dtype=np.float64)
        for axis_index in range(3):
            line_no = 4 + axis_index
            line = _read_required_line(handle, path=path, line_no=line_no)
            parts = line.split()
            if len(parts) < 4:
                raise ValueError("Invalid cube grid-axis line")
            try:
                dim = abs(int(float(parts[0])))
                raw_axis = tuple(float(x) for x in parts[1:4])
            except ValueError as exc:
                raise ValueError(f"Invalid cube grid-axis line {line_no}: {line!r}") from exc
            if dim <= 0:
                raise ValueError("Cube grid dimension must be positive")
            raw_axis_vec = np.asarray(raw_axis, dtype=np.float64)
            nrm = float(np.linalg.norm(raw_axis_vec))
            if nrm < 1e-12:
                raise ValueError("Cube axis vector has zero length")
            unit = raw_axis_vec / nrm
            if not allow_oblique and float(np.linalg.norm(np.cross(unit, canonical[axis_index]))) > 1e-5:
                raise ValueError("Only orthogonal axis-aligned cube grids are supported in this MVP")
            dims.append(dim)
            raw_axes.append(raw_axis)  # type: ignore[arg-type]

        raw_atoms: list[tuple[int, float, float, float, float]] = []
        for atom_index in range(n_atoms):
            line_no = 7 + atom_index
            line = _read_required_line(handle, path=path, line_no=line_no)
            parts = line.split()
            if len(parts) < 5:
                raise ValueError(f"Invalid cube atom line {line_no}: {line!r}")
            try:
                atomic_number = int(float(parts[0]))
                charge = float(parts[1])
                x, y, z = (float(parts[2]), float(parts[3]), float(parts[4]))
            except ValueError as exc:
                raise ValueError(f"Invalid cube atom line {line_no}: {line!r}") from exc
            raw_atoms.append((atomic_number, charge, x, y, z))

        dataset_ids: Tuple[int, ...] = ()
        legacy_angstrom = False
        if n_atoms_raw < 0:
            dataset_ids = _read_dataset_ids_if_present(handle, path=path)
            if dataset_ids:
                # Gaussian multi-orbital cube: negative NATOMS means DSET_IDS;
                # geometry/grid values remain in atomic units.
                values_per_voxel = len(dataset_ids)
            else:
                # Backward compatibility for Molevia <= beta 1.2.37, whose
                # writer used negative NATOMS as an Angstrom marker.
                values_per_voxel = 1
                legacy_angstrom = True
        else:
            values_per_voxel = nval

        coord_scale = 1.0 if legacy_angstrom else BOHR_TO_ANGSTROM
        origin = tuple(float(x) * coord_scale for x in raw_origin)
        axes = tuple(tuple(float(x) * coord_scale for x in axis) for axis in raw_axes)
        spacing = tuple(float(np.linalg.norm(np.asarray(axis, dtype=np.float64))) for axis in axes)
        atoms = tuple(
            CubeAtomRecord(
                atomic_number=atomic_number,
                charge=charge,
                x=x * coord_scale,
                y=y * coord_scale,
                z=z * coord_scale,
            )
            for atomic_number, charge, x, y, z in raw_atoms
        )

        return CubeHeader(
            title=title,
            comment=comment,
            n_atoms_raw=n_atoms_raw,
            origin=origin,  # type: ignore[arg-type]
            dimensions=tuple(dims),  # type: ignore[arg-type]
            axes=axes,  # type: ignore[arg-type]
            spacing=spacing,  # type: ignore[arg-type]
            atoms=atoms,
            values_per_voxel=int(values_per_voxel),
            dataset_ids=dataset_ids,
            coordinate_units="angstrom_legacy" if legacy_angstrom else "bohr",
        )


def read_cube_header(path: str | Path) -> CubeHeader:
    """Read only a cube header and atom block, without loading scalar arrays."""
    path_str = str(path)
    with perf_span("core.cube.read_header", path=path_str):
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return parse_cube_header_stream(handle, path=path_str)


def parse_cube_scalar_values(text: str, *, expected: int, path: str = "") -> np.ndarray:
    """Parse cube scalar values using NumPy rather than Python token loops."""
    with perf_span("core.cube.parse_scalars_numpy", path=str(path), expected=int(expected)):
        if expected < 0:
            raise ValueError("expected scalar count must be non-negative")
        # Gaussian/cubegen output normally uses E exponents, but some tools emit
        # Fortran D exponents.  Normalizing only when needed keeps the common
        # path allocation-light while preserving compatibility.
        if "D" in text or "d" in text:
            text = text.replace("D", "E").replace("d", "e")
        values = np.fromstring(text, sep=" ", dtype=np.float32, count=int(expected))
        if int(values.size) < int(expected):
            raise ValueError(f"Cube scalar data is incomplete: expected {expected}, got {values.size}")
        if values.dtype != np.float32:
            values = values.astype(np.float32, copy=False)
        return np.ascontiguousarray(values[:expected], dtype=np.float32)


def cube_dataset_values(values: np.ndarray, header: CubeHeader, *, dataset_index: int = 0) -> np.ndarray:
    """Extract one dataset from cube values interleaved at each voxel."""
    count = max(1, int(header.values_per_voxel))
    index = int(dataset_index)
    if index < 0 or index >= count:
        raise IndexError(f"cube dataset index out of range: {index} (dataset count {count})")
    flat = np.asarray(values, dtype=np.float32).reshape(-1)
    expected = header.expected_value_count
    if flat.size != expected:
        raise ValueError(f"Cube scalar value count mismatch: expected {expected}, got {flat.size}")
    if count == 1:
        return np.ascontiguousarray(flat, dtype=np.float32)
    interleaved = flat.reshape((header.voxel_count, count), order="C")
    return np.ascontiguousarray(interleaved[:, index], dtype=np.float32)


def cube_values_to_vtk_point_order(values: np.ndarray, dimensions: Tuple[int, int, int]) -> np.ndarray:
    """Return scalar values in vtkImageData point-id order.

    Gaussian cube scalar text is consumed in the historical Molevia order
    ``ix -> iy -> iz``.  vtkImageData point ids use ``x + nx * (y + ny * z)``.
    This conversion exactly matches the previous nested SetValue loop, but it is
    vectorized so it can feed ``numpy_to_vtk`` directly.
    """
    nx, ny, nz = (int(v) for v in dimensions)
    expected = int(nx * ny * nz)
    flat = np.asarray(values, dtype=np.float32).reshape(-1)
    if flat.size != expected:
        raise ValueError(f"Cube scalar value count mismatch: expected {expected}, got {flat.size}")
    arranged = flat.reshape((nx, ny, nz), order="C").ravel(order="F")
    return np.ascontiguousarray(arranged, dtype=np.float32)


def scalar_range(values: np.ndarray) -> Tuple[float, float]:
    flat = np.asarray(values, dtype=np.float32).reshape(-1)
    if flat.size == 0:
        return (0.0, 0.0)
    if np.isnan(flat).all():
        return (float("nan"), float("nan"))
    return (float(np.nanmin(flat)), float(np.nanmax(flat)))


def parse_cube_grid_file(
    path: str | Path,
    *,
    dataset_index: int = 0,
) -> tuple[CubeHeader, VolumeGrid, Tuple[float, float]]:
    """Parse one dataset from a cube file into a backend-neutral VolumeGrid."""
    path_str = str(path)
    with perf_span("core.cube.parse_grid_file", path=path_str, dataset_index=int(dataset_index)):
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            header = parse_cube_header_stream(handle, path=path_str)
            scalar_text = handle.read()
        values = parse_cube_scalar_values(scalar_text, expected=header.expected_value_count, path=path_str)
        selected = cube_dataset_values(values, header, dataset_index=int(dataset_index))
        grid = VolumeGrid(dimensions=header.dimensions, origin=header.origin, axes=header.axes, values=selected)
        return header, grid, scalar_range(selected)
