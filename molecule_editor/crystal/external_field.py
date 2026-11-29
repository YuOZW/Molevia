"""Bounded external crystal fields with explicit units, transforms and provenance.

Records contain JSON data. Grid values use C order (last index changes fastest),
and row-vector coordinates obey ``x_cart = x_source @ matrix + translation``.
VTK is imported only while reading a mesh or generating an isosurface.
"""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from math import prod
from pathlib import Path
import uuid

import numpy as np

from molecule_editor.config.constants import BOHR_TO_ANGSTROM
from molecule_editor.core.parser_progress import check_parser_cancelled, report_parser_progress

FIELD_SCHEMA_VERSION = 1
MAX_FIELD_VOXELS = 8_000_000
MAX_FIELD_POINTS = 2_000_000
MAX_FIELD_TRIANGLES = 2_000_000
MAX_FIELD_FILE_BYTES = 512 * 1024 * 1024
QUANTITIES = ("unknown", "electron_density", "electrostatic_potential", "difference_fourier")
FIELD_METADATA_NAME = "MoleviaFieldMetadata"


def _array(value, shape, name):
    result = np.asarray(value, dtype=np.float64)
    if result.shape != shape or not np.isfinite(result).all():
        raise ValueError(f"Invalid external field {name}.")
    return result


def _json_copy(value):
    return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))


def _issue(code, message):
    return {"code": code, "message": message}


def _source_hash(path: Path, options=None):
    digest = sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            check_parser_cancelled(options, phase="external_field_hash", path=str(path))
            digest.update(chunk)
    return digest.hexdigest()


def canonical_scalar_unit(quantity: str, unit: str) -> tuple[str, float]:
    """Return the canonical unit and multiplicative conversion without guessing."""
    normalized = str(unit or "unknown").strip().casefold().replace("å", "angstrom").replace("³", "^3")
    normalized = normalized.replace(" ", "").replace("a.u.", "au")
    if quantity in {"electron_density", "difference_fourier"}:
        if normalized in {"v", "volt", "ev/e", "hartree/e", "eh/e"}:
            raise ValueError("Density and electrostatic potential units are incompatible.")
        if normalized in {"e/angstrom^3", "electron/angstrom^3", "e/a^3"}:
            return "e/angstrom^3", 1.0
        if normalized in {"e/bohr^3", "electron/bohr^3", "au"}:
            return "e/angstrom^3", 1 / BOHR_TO_ANGSTROM ** 3
    elif quantity == "electrostatic_potential":
        if normalized in {"e/angstrom^3", "electron/angstrom^3", "e/a^3", "e/bohr^3", "electron/bohr^3"}:
            raise ValueError("Electrostatic potential and density units are incompatible.")
        if normalized in {"v", "volt", "ev/e"}:
            return "V", 1.0
        if normalized in {"hartree/e", "eh/e", "au"}:
            return "V", 27.211386245988
    if normalized in {"", "unknown", "?", "."}:
        return "unknown", 1.0
    return str(unit), 1.0


def field_structure_identity(molecule) -> dict:
    """Identify the source structure independently of its displayed packing."""
    crystal = molecule.metadata.get("crystal_structure")
    metadata = getattr(crystal, "metadata", {})
    if crystal is None:
        source_geometry = ([(atom.symbol, *atom.pos()) for atom in molecule.atoms],
                           [(bond.i, bond.j, bond.order) for bond in molecule.bonds])
    else:
        sites = [(site.label, site.element, site.frac.tolist(), site.occupancy,
                  site.disorder_assembly, site.disorder_group) for site in crystal.sites_asym]
        symmetry = [(op.rotation.tolist(), op.translation.tolist()) for op in crystal.symmetry_ops]
        source_geometry = (crystal.cell.frac_to_cart.tolist(), sites, symmetry)
    digest = sha256(json.dumps(source_geometry, allow_nan=False, separators=(",", ":")).encode()).hexdigest()
    return {"source_sha256": metadata.get("cif_source_sha256"), "data_block": metadata.get("data_block"),
            "structure_sha256": digest}


def _cell_matrix(molecule):
    crystal = molecule.metadata.get("crystal_structure")
    cell = getattr(crystal, "cell", None)
    if cell is not None:
        return np.asarray(cell.frac_to_cart, dtype=float)
    metadata = molecule.metadata.get("crystal_unit_cell") or {}
    return _array(metadata.get("frac_to_cart"), (3, 3), "crystal cell")


def _read_cube(path, dataset_index, options):
    from molecule_editor.core.cube_fast import cube_dataset_values, parse_cube_header_stream, parse_cube_scalar_values

    with path.open("r", encoding="utf-8", errors="strict") as stream:
        # Preserve source geometry before the established Cube parser normalizes Bohr.
        raw = [stream.readline() for _ in range(6)]
        if any(not row for row in raw):
            raise ValueError("Cube header is incomplete.")
        raw_origin = [float(value) for value in raw[2].split()[1:4]]
        counts = [int(row.split()[0]) for row in raw[3:6]]
        raw_axes = [[float(value) for value in row.split()[1:4]] for row in raw[3:6]]
        if any(value < 0 for value in counts) and not all(value < 0 for value in counts):
            raise ValueError("Cube voxel-count unit signs are inconsistent.")
        count = prod(abs(value) for value in counts)
        if not 0 < count <= MAX_FIELD_VOXELS:
            raise ValueError("External grid exceeds the supported voxel count.")
        stream.seek(0)
        header = parse_cube_header_stream(stream, path=str(path), allow_oblique=True)
        if header.expected_value_count > MAX_FIELD_VOXELS * 8:
            raise ValueError("Cube datasets exceed the supported value count.")
        chunks = []
        while chunk := stream.read(1024 * 1024):
            check_parser_cancelled(options, phase="external_field_read", path=str(path))
            chunks.append(chunk)
            report_parser_progress(options, "external_field_read", current=min(stream.tell(), path.stat().st_size),
                                   total=path.stat().st_size, path=str(path), parser="external_field")
        values = parse_cube_scalar_values("".join(chunks), expected=header.expected_value_count, path=str(path))
        selected = cube_dataset_values(values, header, dataset_index=dataset_index)
    unit = "angstrom" if all(value < 0 for value in counts) or header.coordinate_units == "angstrom_legacy" else "bohr"
    return {"grid": {"dimensions": list(header.dimensions), "origin": raw_origin, "axes": raw_axes,
                     "values": selected.tolist()},
            "metadata": {"coordinate_system": "cartesian", "coordinate_unit": unit},
            "source_details": {"title": header.title, "comment": header.comment, "dataset_index": dataset_index,
                               "dataset_ids": list(header.dataset_ids), "axis_order": "ijk_C_last_fastest"}}


def _vtk_progress(algorithm, options, phase, path=""):
    def progress(caller, _event):
        token = getattr(options, "parser_cancel_token", None)
        if token is not None and token.is_cancelled():
            caller.AbortExecuteOn()
        report_parser_progress(options, phase, current=round(caller.GetProgress() * 1000), total=1000,
                               path=path, parser="external_field")
    algorithm.AddObserver("ProgressEvent", progress)


def _polydata_mesh(data):
    from vtkmodules.util.numpy_support import vtk_to_numpy

    count, triangles = data.GetNumberOfPoints(), data.GetNumberOfPolys()
    if count > MAX_FIELD_POINTS or triangles > MAX_FIELD_TRIANGLES:
        raise ValueError("External surface exceeds the supported mesh size.")
    if not count:
        return {"points": [], "triangles": [], "scalars": []}
    points = vtk_to_numpy(data.GetPoints().GetData()).astype(float)
    connectivity = vtk_to_numpy(data.GetPolys().GetConnectivityArray())
    offsets = vtk_to_numpy(data.GetPolys().GetOffsetsArray())
    if np.any(np.diff(offsets) != 3):
        raise ValueError("Surface triangulation failed.")
    scalars = data.GetPointData().GetScalars()
    if scalars is not None and scalars.GetNumberOfComponents() != 1:
        raise ValueError("External field requires one scalar per surface vertex.")
    values = vtk_to_numpy(scalars).astype(float).reshape(-1) if scalars is not None else []
    return {"points": points.tolist(), "triangles": connectivity.reshape((-1, 3)).tolist(),
            "scalars": values.tolist() if hasattr(values, "tolist") else values}


def _read_vtp(path, options):
    from vtkmodules.vtkFiltersCore import vtkTriangleFilter
    from vtkmodules.vtkIOXML import vtkXMLPolyDataReader

    reader = vtkXMLPolyDataReader()
    reader.SetFileName(str(path))
    _vtk_progress(reader, options, "external_field_read", str(path))
    reader.Update()
    check_parser_cancelled(options, phase="external_field_read", path=str(path))
    if reader.GetErrorCode():
        raise ValueError("External VTP surface could not be read.")
    raw = reader.GetOutput()
    if raw.GetNumberOfPoints() > MAX_FIELD_POINTS or raw.GetNumberOfCells() > MAX_FIELD_TRIANGLES:
        raise ValueError("External surface exceeds the supported mesh size.")
    metadata = {}
    encoded = raw.GetFieldData().GetAbstractArray(FIELD_METADATA_NAME)
    if encoded is not None and encoded.GetNumberOfValues():
        metadata = json.loads(encoded.GetValue(0))
        if not isinstance(metadata, dict):
            raise ValueError("VTP field metadata must be a JSON object.")
    triangulate = vtkTriangleFilter()
    triangulate.SetInputData(raw)
    triangulate.PassVertsOff()
    triangulate.PassLinesOff()
    _vtk_progress(triangulate, options, "external_field_triangulate", str(path))
    triangulate.Update()
    check_parser_cancelled(options, phase="external_field_triangulate", path=str(path))
    return {"mesh": _polydata_mesh(triangulate.GetOutput()), "metadata": metadata,
            "source_details": {"metadata_field": FIELD_METADATA_NAME}}


def _coordinate_conversion(record, molecule, settings):
    source_unit = str(settings.get("coordinate_unit", record.get("source_coordinate_units", "unknown")))
    system = str(settings.get("coordinate_system", record.get("coordinate_system", "unknown")))
    if system not in {"cartesian", "fractional", "unknown"}:
        raise ValueError("Coordinate system must be cartesian, fractional, or unknown.")
    basis = np.eye(3)
    issues = []
    if system == "fractional":
        basis = _cell_matrix(molecule)
        source_unit = "fractional"
    elif system == "unknown" or source_unit not in {"angstrom", "bohr"}:
        issues.append(_issue("external_coordinates_unknown", "外部データの座標系または長さの単位を指定してください。"))
    elif source_unit == "bohr":
        basis *= BOHR_TO_ANGSTROM
    correction = _array(settings.get("matrix", record.get("transform", {}).get("matrix", np.eye(3))), (3, 3), "correction matrix")
    translation = _array(settings.get("translation", record.get("transform", {}).get("translation", [0, 0, 0])), (3,), "translation")
    if abs(float(np.linalg.det(correction))) < 1e-12:
        raise ValueError("External field correction matrix is singular.")
    reason = str(settings.get("reason", record.get("transform", {}).get("reason", "")))
    if (not np.allclose(correction, np.eye(3)) or np.any(translation)) and not reason.strip():
        raise ValueError("座標補正の根拠を入力してください。")
    return basis @ correction, translation, source_unit, system, correction, reason, issues


def _contour_grid(grid, isovalue, options=None):
    from vtkmodules.util.numpy_support import numpy_to_vtk
    from vtkmodules.vtkCommonDataModel import vtkImageData
    from vtkmodules.vtkFiltersCore import vtkFlyingEdges3D

    check_parser_cancelled(options, phase="external_field_surface")
    dimensions = tuple(grid["dimensions"])
    image = vtkImageData()
    image.SetDimensions(*dimensions)
    values = np.asarray(grid["values"], dtype=np.float32).reshape(dimensions, order="C").ravel(order="F")
    image.GetPointData().SetScalars(numpy_to_vtk(values, deep=True))
    contour = vtkFlyingEdges3D()
    contour.SetInputData(image)
    contour.SetValue(0, float(isovalue))
    contour.ComputeNormalsOff()
    _vtk_progress(contour, options, "external_field_surface")
    contour.Update()
    check_parser_cancelled(options, phase="external_field_surface")
    mesh = _polydata_mesh(contour.GetOutput())
    if mesh["points"]:
        mesh["points"] = (np.asarray(mesh["points"]) @ np.asarray(grid["axes"]) + grid["origin"]).tolist()
    return mesh


def read_external_field(path, molecule, settings=None, *, options=None) -> dict:
    path = Path(path)
    settings = dict(settings or {})
    if path.stat().st_size > MAX_FIELD_FILE_BYTES:
        raise ValueError("External field file exceeds the supported file size.")
    check_parser_cancelled(options, phase="external_field_read", path=str(path))
    source_hash = _source_hash(path, options)
    suffix = path.suffix.lower()
    if suffix in {".cube", ".cub"}:
        content = _read_cube(path, int(settings.get("dataset_index", 0)), options)
        kind, file_format = "grid", "gaussian_cube"
    elif suffix == ".vtp":
        content = _read_vtp(path, options)
        kind, file_format = "mesh", "vtk_xml_polydata"
    else:
        raise ValueError("External field format must be Gaussian Cube or VTK XML PolyData (.vtp).")
    metadata = content["metadata"]
    merged = {**metadata, **settings}
    file_provenance = metadata.get("provenance", {})
    supplied_provenance = settings.get("provenance", {})
    if not isinstance(file_provenance, dict) or not isinstance(supplied_provenance, dict):
        raise ValueError("外部場の出典をJSONオブジェクトで指定してください。")
    merged["provenance"] = {**file_provenance, **supplied_provenance}
    declared_iso = metadata.get("isovalue")
    if "isovalue" not in settings:
        merged.pop("isovalue", None)
    content["source_details"]["declared_isovalue"] = declared_iso
    if kind == "mesh":
        content["source_details"]["declared_metadata"] = metadata
    if _source_hash(path, options) != source_hash:
        raise ValueError("External field file changed while it was being read.")
    record = {"schema_version": FIELD_SCHEMA_VERSION, "id": str(uuid.uuid4()), "name": path.stem, "kind": kind,
              "source": {"path": str(path.resolve()), "sha256": source_hash, "format": file_format},
              "source_details": content["source_details"], "source_data": content[kind],
              "source_coordinate_units": metadata.get("coordinate_unit", "unknown"),
              "coordinate_system": metadata.get("coordinate_system", "unknown"),
              "source_scalar_unit": metadata.get("scalar_unit", "unknown"), "quantity": metadata.get("quantity", "unknown"),
              "target": field_structure_identity(molecule), "provenance": metadata.get("provenance") or {},
              "declared_target": metadata.get("target") or {}, "declared_cell": metadata.get("cell"),
              "display": {}, "transform": {}, "issues": []}
    return rebuild_external_field(record, molecule, merged, options=options)


def rebuild_external_field(record, molecule, settings=None, *, options=None) -> dict:
    settings = dict(settings or {})
    result = deepcopy(record)
    result["name"] = str(settings.get("name", result.get("name", "External field")))
    if "dataset_index" in settings and int(settings["dataset_index"]) != result.get("source_details", {}).get("dataset_index", 0):
        raise ValueError("別のCubeデータセットは外部場として新しく読み込んでください。")
    quantity = str(settings.get("quantity", result.get("quantity", "unknown")))
    if quantity not in QUANTITIES:
        raise ValueError("Unknown external field quantity.")
    unit = str(settings.get("scalar_unit", result.get("source_scalar_unit", "unknown")))
    canonical, factor = canonical_scalar_unit(quantity, unit)
    matrix, translation, source_unit, system, correction, reason, issues = _coordinate_conversion(result, molecule, settings)
    result.update(quantity=quantity, scalar_unit=canonical, source_scalar_unit=unit, coordinate_units="angstrom",
                  source_coordinate_units=source_unit, coordinate_system=system)
    result["provenance"] = _json_copy(settings.get("provenance", result.get("provenance") or {}))
    if not isinstance(result["provenance"], dict):
        raise ValueError("外部場の出典をJSONオブジェクトで指定してください。")
    result["transform"] = {"matrix": correction.tolist(), "translation": translation.tolist(), "reason": reason,
                           "resolved_matrix": matrix.tolist(), "convention": "row_vector_xM_plus_t"}
    if settings.get("target_hash"):
        result["declared_target"] = {**result.get("declared_target", {}), "source_sha256": str(settings["target_hash"])}
    if "cell" in settings:
        result["declared_cell"] = settings["cell"]
    if quantity == "unknown":
        issues.append(_issue("external_quantity_unknown", "外部場の物理量は不明です。"))
    if canonical == "unknown":
        issues.append(_issue("external_scalar_unit_unknown", "外部場の値の単位は不明です。"))
    elif factor == 1 and canonical == unit and unit not in {"e/angstrom^3", "V"}:
        issues.append(_issue("external_scalar_unit_unconverted", f"値の単位 {unit} は変換していません。"))
    source = result["source_data"]
    kind = result["kind"]
    if kind == "grid":
        values = np.asarray(source["values"], dtype=float) * factor
        grid = {"dimensions": source["dimensions"], "origin": (np.asarray(source["origin"]) @ matrix + translation).tolist(),
                "axes": (np.asarray(source["axes"]) @ matrix).tolist(), "values": values.tolist()}
        result["grid"] = grid
        if not np.allclose(grid["origin"], [0, 0, 0], atol=1e-8):
            issues.append(_issue("external_origin_offset", "外部格子の原点は結晶原点と異なります。記録した位置を使用します。"))
    elif kind == "mesh":
        values = np.asarray(source.get("scalars") or [], dtype=float) * factor
        points = np.asarray(source["points"], dtype=float).reshape((-1, 3))
        result["mesh"] = {"points": (points @ matrix + translation).tolist(), "triangles": source["triangles"], "scalars": values.tolist()}
    else:
        raise ValueError("Unknown external field data kind.")
    if values.size and not np.isfinite(values).all():
        raise ValueError("External field scalar values must be finite.")
    scalar_range = [float(values.min()), float(values.max())] if values.size else [0.0, 1.0]
    if scalar_range[0] == scalar_range[1]:
        scalar_range = [scalar_range[0] - .5, scalar_range[1] + .5]
    previous = result.get("display") or {}
    declared_iso = result["source_details"].get("declared_isovalue")
    default_iso = scalar_range[0] / 2 + scalar_range[1] / 2 if kind == "grid" else None
    if declared_iso is not None:
        default_iso = float(declared_iso) * factor
    previous_settings = result.get("settings") or {}
    isovalue = settings.get("isovalue", previous_settings.get("isovalue", previous.get("isovalue")))
    configured_range = settings.get("scalar_range", previous_settings.get("scalar_range", previous.get("scalar_range")))
    display = {"isovalue": default_iso if isovalue is None else float(isovalue),
               "color": settings.get("color", previous.get("color", [80, 150, 225])),
               "opacity": float(settings.get("opacity", previous.get("opacity", .5))),
               "visible": bool(settings.get("visible", previous.get("visible", True))),
               "scalar_range": scalar_range if configured_range is None else configured_range,
               "colorbar": bool(settings.get("colorbar", previous.get("colorbar", True))),
               "color_mode": str(settings.get("color_mode", previous.get("color_mode", "scalar" if values.size else "solid")))}
    result["scalar_data_available"] = bool(values.size)
    result["data_scalar_range"] = [float(values.min()), float(values.max())] if values.size else None
    if kind == "mesh" and display["isovalue"] is None:
        issues.append(_issue("external_isovalue_unknown", "外部面の等値値は不明です。"))
    declared_target = result.get("declared_target") or {}
    if not any(declared_target.get(key) for key in ("source_sha256", "data_block", "structure_sha256")):
        issues.append(_issue("external_target_unverified", "外部データに対象構造の識別情報がなく、現在の結晶への対応は未検証です。"))
    result["settings"] = {"quantity": quantity, "scalar_unit": unit, "coordinate_unit": source_unit,
                          "coordinate_system": system, "provenance": result["provenance"],
                          "matrix": correction.tolist(), "translation": translation.tolist(), "reason": reason,
                          **display, "isovalue": isovalue, "scalar_range": configured_range}
    result["display"] = display
    # Explicit unknown coordinates remain inspectable without fabricating placement.
    result["surface"] = ({"points": [], "triangles": [], "scalars": []} if any(row["code"] == "external_coordinates_unknown" for row in issues)
                         else _contour_grid(result["grid"], display["isovalue"], options) if kind == "grid" else deepcopy(result["mesh"]))
    result["issues"] = issues
    validate_external_field(result)
    return result


def _validate_mesh(mesh):
    points = np.asarray(mesh.get("points"), dtype=float)
    triangles = np.asarray(mesh.get("triangles"))
    scalars = np.asarray(mesh.get("scalars") or [], dtype=float)
    if not points.size:
        points = points.reshape((0, 3))
    if not triangles.size:
        triangles = triangles.reshape((0, 3))
    if points.ndim != 2 or points.shape[1] != 3 or len(points) > MAX_FIELD_POINTS or not np.isfinite(points).all():
        raise ValueError("Invalid external surface points.")
    if triangles.ndim != 2 or triangles.shape[1] != 3 or len(triangles) > MAX_FIELD_TRIANGLES:
        raise ValueError("Invalid external surface triangles.")
    if triangles.size and (not np.issubdtype(triangles.dtype, np.integer) or triangles.min() < 0 or triangles.max() >= len(points)):
        raise ValueError("External surface triangle indices are invalid.")
    if scalars.shape not in {(0,), (len(points),)} or not np.isfinite(scalars).all():
        raise ValueError("External surface scalars are invalid.")


def validate_external_field(record) -> dict:
    if not isinstance(record, dict) or type(record.get("schema_version")) is not int or record["schema_version"] != FIELD_SCHEMA_VERSION:
        raise ValueError("Unsupported external field schema version.")
    if (not isinstance(record.get("source"), dict) or not isinstance(record.get("id"), str)
            or not isinstance(record.get("name"), str)):
        raise ValueError("External field identity is invalid.")
    if not isinstance(record.get("provenance"), dict):
        raise ValueError("External field provenance must be a JSON object.")
    for key in ("target", "declared_target"):
        if not isinstance(record.get(key), dict):
            raise ValueError("External field target must be a JSON object.")
    source = record["source"]
    digest = source.get("sha256")
    if (not isinstance(source.get("path"), str) or not isinstance(digest, str) or len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest)
            or source.get("format") not in {"gaussian_cube", "vtk_xml_polydata"}):
        raise ValueError("External field source provenance is invalid.")
    if (record.get("quantity") not in QUANTITIES or record.get("coordinate_units") != "angstrom"
            or not isinstance(record.get("scalar_unit"), str)):
        raise ValueError("External field units or quantity are invalid.")
    matrix = _array(record.get("transform", {}).get("resolved_matrix"), (3, 3), "resolved matrix")
    if abs(float(np.linalg.det(matrix))) < 1e-15:
        raise ValueError("External field coordinate transform is singular.")
    _array(record.get("transform", {}).get("translation"), (3,), "translation")
    if record.get("kind") == "grid":
        for grid in (record.get("grid"), record.get("source_data")):
            if not isinstance(grid, dict):
                raise ValueError("External grid is missing.")
            dims = grid.get("dimensions")
            if not isinstance(dims, (list, tuple)) or len(dims) != 3 or any(type(value) is not int or value < 2 for value in dims):
                raise ValueError("External grid dimensions must contain three integers >= 2.")
            count = prod(dims)
            if count > MAX_FIELD_VOXELS:
                raise ValueError("External grid exceeds the supported voxel count.")
            _array(grid.get("origin"), (3,), "origin")
            axes = _array(grid.get("axes"), (3, 3), "grid axes")
            if abs(float(np.linalg.det(axes))) < 1e-15:
                raise ValueError("External grid axes are singular.")
            _array(grid.get("values"), (count,), "scalar values")
    elif record.get("kind") == "mesh":
        _validate_mesh(record.get("source_data") or {})
        _validate_mesh(record.get("mesh") or {})
    else:
        raise ValueError("External field kind is invalid.")
    _validate_mesh(record.get("surface") or {})
    display = record.get("display") or {}
    bounds = _array(display.get("scalar_range"), (2,), "color range")
    iso = display.get("isovalue")
    if bounds[0] >= bounds[1] or (record["kind"] == "grid" and iso is None) or (iso is not None and not np.isfinite(float(iso))):
        raise ValueError("External field display range is invalid.")
    if not 0 <= float(display.get("opacity", -1)) <= 1:
        raise ValueError("External field opacity must be between zero and one.")
    color = display.get("color")
    if not isinstance(color, (list, tuple)) or len(color) != 3 or any(type(c) is not int or not 0 <= c <= 255 for c in color):
        raise ValueError("External field color must contain three integers in 0..255.")
    if display.get("color_mode") not in {"scalar", "solid"}:
        raise ValueError("External field color mode is invalid.")
    if "hirshfeld" in record:
        from molecule_editor.crystal.hirshfeld import validate_hirshfeld

        validate_hirshfeld(record["hirshfeld"], record["surface"], layer=record)
    return _json_copy(record)


def external_field_issues(record, molecule, base_path=None, *, check_source=True) -> list[dict]:
    issues = deepcopy(record.get("issues") or [])
    identity = field_structure_identity(molecule)
    for expected in (record.get("target") or {}, record.get("declared_target") or {}):
        for key in ("source_sha256", "data_block", "structure_sha256"):
            if expected.get(key) and identity.get(key) != expected[key]:
                issues.append(_issue("external_target_mismatch", f"外部場の対象構造 {key} が現在の構造と一致しません。"))
    declared = record.get("declared_cell")
    if declared is not None:
        matrix = declared.get("frac_to_cart") if isinstance(declared, dict) else declared
        if not np.allclose(_array(matrix, (3, 3), "declared cell"), _cell_matrix(molecule), atol=1e-5, rtol=1e-6):
            issues.append(_issue("external_cell_mismatch", "外部データの単位胞が現在の結晶と一致しません。"))
    source = record.get("source") or {}
    if not check_source:
        return issues
    path = Path(source.get("path", ""))
    if not path.is_absolute() and base_path is not None:
        path = Path(base_path) / path
    try:
        current_hash = _source_hash(path) if path.is_file() else None
    except OSError:
        current_hash = None
    if current_hash is None:
        issues.append(_issue("external_source_unavailable", "外部データの参照元ファイルを読み取れません。埋め込まれた状態を使用します。"))
    elif current_hash != source.get("sha256"):
        issues.append(_issue("external_source_changed", "外部データの参照元ファイルが保存時から変更されています。"))
    return issues
