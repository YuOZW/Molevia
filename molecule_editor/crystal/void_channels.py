"""Probe-center free volume with exact Cartesian periodic atom exclusion."""

from base64 import b64decode, b64encode
from copy import deepcopy
from hashlib import sha256
from itertools import product
import json
from math import prod
import uuid
import zlib

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from molecule_editor.core.parser_progress import check_parser_cancelled, report_parser_progress
from molecule_editor.crystal.analysis import VDW_RADII
from molecule_editor.crystal.external_field import field_structure_identity
from molecule_editor.crystal.periodic_connectivity import periodic_graph_components


MAX_GRID_RESOLUTION = 64
MAX_ATOM_IMAGES = 500_000
MAX_MESH_TRIANGLES = 2_000_000
GRID_ENCODING = "zlib_base64_int32_little_endian_C"


def _copy(value):
    return json.loads(json.dumps(value, allow_nan=False))


def _settings(values, molecule):
    values = dict(values or {})
    crystal = molecule.metadata.get("crystal_structure")
    if crystal is None:
        raise ValueError("Void analysis requires a source CIF crystal.")
    defaults = {
        "grid_resolution": 24, "probe_radius": 1.2,
        "vdw_radii": {"source": "Molevia VDW_RADII", "values": dict(VDW_RADII)},
        "excluded_site_indices": [], "included_site_indices": None,
        "hydrogen": "as_cif", "occupancy": "full_only", "disorder": "ordered_only",
        "visible": True, "opacity": .45, "selected_component": None,
    }
    result = {**defaults, **values}
    resolution = result["grid_resolution"]
    if type(resolution) is not int or not 8 <= resolution <= MAX_GRID_RESOLUTION:
        raise ValueError("Void grid resolution must be an integer in 8..64.")
    radius = result["probe_radius"]
    if type(radius) not in (int, float) or not np.isfinite(radius) or not 0 <= radius <= 20:
        raise ValueError("Probe radius must be a finite length in 0..20 angstrom.")
    if result["hydrogen"] not in {"as_cif", "exclude"} or result["occupancy"] not in {"full_only", "positive"}:
        raise ValueError("Invalid hydrogen or occupancy policy.")
    if result["disorder"] not in {"ordered_only", "explicit"}:
        raise ValueError("Invalid disorder policy.")
    if result["disorder"] == "explicit" and result["included_site_indices"] is None:
        raise ValueError("Explicit disorder requires an included site list.")
    count = len(crystal.sites_asym)
    for key in ("excluded_site_indices", "included_site_indices"):
        indices = result[key]
        if key == "included_site_indices" and indices is None:
            continue
        if (not isinstance(indices, list) or any(type(index) is not int or not 0 <= index < count for index in indices)
                or len(indices) != len(set(indices))):
            raise ValueError("Void atom selections must contain unique source site indices.")
    radii = result["vdw_radii"]
    if not isinstance(radii, dict) or not isinstance(radii.get("source"), str) or not radii["source"].strip():
        raise ValueError("A named vdW radius table is required.")
    table = radii.get("values")
    if (not isinstance(table, dict) or any(not isinstance(symbol, str) or type(value) not in (int, float)
                                         or not np.isfinite(value) or value <= 0 for symbol, value in table.items())):
        raise ValueError("vdW radius values must be positive finite lengths.")
    if type(result["visible"]) is not bool or type(result["opacity"]) not in (int, float) or not 0 <= result["opacity"] <= 1:
        raise ValueError("Invalid void display settings.")
    selected = result["selected_component"]
    if selected is not None and (type(selected) is not int or selected < 1):
        raise ValueError("A selected void component must be a positive integer.")
    return _copy(result)


def _selected_sites(crystal, settings):
    included = settings["included_site_indices"]
    excluded = set(settings["excluded_site_indices"])
    selected = []
    for index, site in enumerate(crystal.sites_asym):
        if index in excluded or included is not None and index not in included:
            continue
        if settings["hydrogen"] == "exclude" and site.element in {"H", "D", "T"}:
            continue
        occupancy = site.occupancy
        if occupancy is None or not np.isfinite(occupancy) or occupancy <= 0:
            continue
        if settings["occupancy"] == "full_only" and not np.isclose(occupancy, 1, atol=1e-8, rtol=0):
            continue
        if settings["disorder"] == "ordered_only" and (site.disorder_assembly or site.disorder_group):
            continue
        if site.element not in settings["vdw_radii"]["values"]:
            raise ValueError(f"Declare a vdW radius for {site.element} before void analysis.")
        selected.append(index)
    if settings["disorder"] == "explicit":
        assemblies = {}
        for index in selected:
            site = crystal.sites_asym[index]
            if site.disorder_assembly and site.disorder_group:
                assemblies.setdefault(site.disorder_assembly, set()).add(site.disorder_group)
        if any(len(groups) > 1 for groups in assemblies.values()):
            raise ValueError("Select one mutually exclusive disorder group per assembly for the void model.")
    return selected


def probe_free_grid(molecule, settings=None, *, options=None):
    """Compute sampled free probe-center locations, returning mask and adopted sites."""
    settings = _settings(settings, molecule)
    crystal = molecule.metadata["crystal_structure"]
    matrix = np.asarray(crystal.cell.frac_to_cart, dtype=float)
    if matrix.shape != (3, 3) or not np.isfinite(matrix).all() or abs(np.linalg.det(matrix)) < 1e-12:
        raise ValueError("Void analysis requires a finite nonsingular unit cell.")
    inverse = np.linalg.inv(matrix)
    resolution = settings["grid_resolution"]
    dimensions = (resolution,) * 3
    fractional = (np.indices(dimensions, dtype=float).reshape(3, -1).T + .5) / resolution
    points = fractional @ matrix
    tree = cKDTree(points)
    occupied = np.zeros(len(points), dtype=bool)
    sites = _selected_sites(crystal, settings)
    seen = set()
    image_count = 0
    for site_position, site_index in enumerate(sites):
        check_parser_cancelled(options, phase="void_atom_images")
        site = crystal.sites_asym[site_index]
        radius = settings["vdw_radii"]["values"][site.element] + settings["probe_radius"]
        margin = radius * np.linalg.norm(inverse, axis=0)
        for operation in crystal.symmetry_ops:
            base = np.asarray(operation.apply(site.frac), dtype=float) % 1
            bounds = [range(int(np.ceil(-margin[axis] - base[axis])),
                            int(np.floor(1 + margin[axis] - base[axis])) + 1) for axis in range(3)]
            if image_count + prod(len(bound) for bound in bounds) > MAX_ATOM_IMAGES:
                raise ValueError("The periodic probe environment exceeds the supported atom-image count.")
            for shift in product(*bounds):
                image_count += 1
                if image_count % 256 == 0:
                    check_parser_cancelled(options, phase="void_atom_images")
                center = (base + shift) @ matrix
                key = (site.element, radius, *np.round(center, 10))
                if key in seen:
                    continue
                seen.add(key)
                neighbors = tree.query_ball_point(center, radius)
                occupied[neighbors] = True
        report_parser_progress(options, "void_atom_images", current=site_position + 1, total=len(sites), parser="void_channels")
    check_parser_cancelled(options, phase="void_grid")
    return (~occupied).reshape(dimensions), sites, settings


def label_periodic_voids(free, *, options=None):
    """Label face-connected free voxels and determine winding across periodic seams."""
    free = np.asarray(free, dtype=bool)
    if free.ndim != 3 or any(size < 2 for size in free.shape):
        raise ValueError("A void mask must be a three-dimensional grid.")
    check_parser_cancelled(options, phase="void_components")
    labels, count = ndimage.label(free, ndimage.generate_binary_structure(3, 1))
    seam_edges = set()
    for axis in range(3):
        first = np.take(labels, 0, axis=axis)
        last = np.take(labels, labels.shape[axis] - 1, axis=axis)
        valid = (first > 0) & (last > 0)
        pairs = np.unique(np.stack((last[valid], first[valid]), axis=-1), axis=0)
        shift = tuple(1 if index == axis else 0 for index in range(3))
        for source, target in pairs:
            seam_edges.add((int(source) - 1, int(target) - 1, shift))
    quotient = periodic_graph_components(int(count), sorted(seam_edges), options=options)
    mapping = np.zeros(count + 1, dtype=np.int32)
    topology = []
    for identifier, component in enumerate(quotient, 1):
        mapping[np.asarray(component["nodes"]) + 1] = identifier
        topology.append({"id": identifier, "dimension": component["dimension"], "directions": component["directions"]})
    final = mapping[labels]
    counts = np.bincount(final.reshape(-1), minlength=len(topology) + 1)
    for item in topology:
        item["voxel_count"] = int(counts[item["id"]])
    return final, topology


def _encode_labels(labels):
    raw = np.asarray(labels, dtype="<i4").tobytes(order="C")
    return b64encode(zlib.compress(raw)).decode("ascii"), sha256(raw).hexdigest()


def decode_void_labels(record):
    grid = record["grid"]
    dims = grid["dimensions"]
    if grid.get("encoding") != GRID_ENCODING or not isinstance(dims, list) or len(dims) != 3:
        raise ValueError("Invalid saved void grid encoding.")
    if any(type(value) is not int or not 8 <= value <= MAX_GRID_RESOLUTION for value in dims):
        raise ValueError("Invalid saved void grid dimensions.")
    expected = prod(dims) * 4
    try:
        compressed = b64decode(grid["labels"], validate=True)
        decoder = zlib.decompressobj()
        raw = decoder.decompress(compressed, expected + 1)
        if len(raw) != expected or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
            raise ValueError("Void grid size differs from its declared dimensions.")
    except (TypeError, ValueError, zlib.error) as exc:
        raise ValueError("The saved void grid cannot be decoded.") from exc
    if sha256(raw).hexdigest() != grid.get("sha256"):
        raise ValueError("The saved void grid hash differs from its contents.")
    return np.frombuffer(raw, dtype="<i4").reshape(dims)


def build_void_channels(molecule, settings=None, *, options=None):
    free, sites, normalized = probe_free_grid(molecule, settings, options=options)
    labels, components = label_periodic_voids(free, options=options)
    matrix = np.asarray(molecule.metadata["crystal_structure"].cell.frac_to_cart, dtype=float)
    cell_volume = abs(float(np.linalg.det(matrix)))
    voxel_volume = cell_volume / labels.size
    for component in components:
        component["volume"] = component["voxel_count"] * voxel_volume
        component["fraction"] = component["voxel_count"] / labels.size
    encoded, digest = _encode_labels(labels)
    if normalized["selected_component"] is not None and normalized["selected_component"] > len(components):
        normalized["selected_component"] = None
    record = {
        "schema_version": 1, "kind": "void_channel", "id": str(uuid.uuid4()), "name": "Probe void / channel",
        "model": "periodic_probe_center_accessible_grid", "target": field_structure_identity(molecule),
        "cell": matrix.tolist(), "settings": normalized, "adopted_sites": sites,
        "grid": {"dimensions": list(labels.shape), "sample_offset": [.5, .5, .5],
                 "encoding": GRID_ENCODING, "labels": encoded, "sha256": digest},
        "components": components, "cell_volume": cell_volume, "voxel_volume": voxel_volume,
        "void_volume": int(free.sum()) * voxel_volume, "void_fraction": float(free.mean()),
        "denominator": "unit_cell_volume", "connectivity": "six_face_neighbors_periodic",
        "surface": "voxel_boundary_with_unit_cell_caps", "issues": [],
    }
    validate_void_channels(record, molecule)
    return record


def void_component_mesh(record, component_id=None, *, options=None):
    """Return an embedded voxel boundary, capped at the displayed unit-cell box."""
    labels = decode_void_labels(record)
    if component_id is None:
        component_id = record["settings"].get("selected_component")
    if component_id is not None and not 1 <= component_id <= len(record["components"]):
        raise ValueError("The requested void component does not exist.")
    selected = labels > 0 if component_id is None else labels == component_id
    matrix = np.asarray(record["cell"])
    shape = np.asarray(labels.shape)
    point_ids, points, triangles = {}, [], []
    # Each face is oriented outward. Cell-boundary caps are explicit finite-view geometry.
    faces = (
        (0, -1, ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0))),
        (0, 1, ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1))),
        (1, -1, ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1))),
        (1, 1, ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0))),
        (2, -1, ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0))),
        (2, 1, ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))),
    )
    for axis, direction, corners in faces:
        neighbor = np.roll(selected, -direction, axis=axis)
        boundary_slice = [slice(None)] * 3
        boundary_slice[axis] = -1 if direction > 0 else 0
        neighbor[tuple(boundary_slice)] = False
        cells = np.argwhere(selected & ~neighbor)
        for index, cell in enumerate(cells):
            if index % 1024 == 0:
                check_parser_cancelled(options, phase="void_surface")
            indices = []
            for offset in corners:
                corner = tuple(int(value) for value in cell + offset)
                if corner not in point_ids:
                    point_ids[corner] = len(points)
                    points.append((np.asarray(corner) / shape @ matrix).tolist())
                indices.append(point_ids[corner])
            triangles.extend(((indices[0], indices[1], indices[2]), (indices[0], indices[2], indices[3])))
            if len(triangles) > MAX_MESH_TRIANGLES:
                raise ValueError("The void boundary exceeds the supported triangle count.")
    return {"points": points, "triangles": [list(triangle) for triangle in triangles]}


def validate_void_channels(record, molecule=None):
    if (not isinstance(record, dict) or record.get("schema_version") != 1 or record.get("kind") != "void_channel"
            or not isinstance(record.get("id"), str) or not isinstance(record.get("name"), str)):
        raise ValueError("Invalid saved void analysis identity.")
    if record.get("model") != "periodic_probe_center_accessible_grid":
        raise ValueError("Unsupported void calculation model.")
    cell = np.asarray(record.get("cell"), dtype=float)
    if cell.shape != (3, 3) or not np.isfinite(cell).all() or abs(np.linalg.det(cell)) < 1e-12:
        raise ValueError("Invalid saved void cell.")
    labels = decode_void_labels(record)
    components = record.get("components")
    if not isinstance(components, list):
        raise ValueError("Invalid saved void components.")
    if labels.min() < 0 or labels.max() > len(components):
        raise ValueError("Saved void grid references an invalid component.")
    if (record.get("denominator") != "unit_cell_volume" or record.get("connectivity") != "six_face_neighbors_periodic"
            or record.get("surface") != "voxel_boundary_with_unit_cell_caps"
            or record["grid"].get("sample_offset") != [.5, .5, .5]):
        raise ValueError("Invalid void model or sampling convention.")
    counts = np.bincount(labels.ravel(), minlength=len(components) + 1)
    reconstructed, topology = label_periodic_voids(labels > 0)
    if not np.array_equal(labels, reconstructed):
        raise ValueError("Saved void components differ from periodic grid connectivity.")
    volume = abs(float(np.linalg.det(cell)))
    voxel_volume = volume / labels.size
    for index, component in enumerate(components, 1):
        if (component.get("id") != index or component.get("voxel_count") != int(counts[index])
                or not np.isclose(component.get("volume", -1), counts[index] * voxel_volume, rtol=1e-10, atol=1e-10)
                or not np.isclose(component.get("fraction", -1), counts[index] / labels.size, rtol=1e-10, atol=1e-10)):
            raise ValueError("Saved void component area or volume is inconsistent.")
        basis = component.get("directions")
        if not isinstance(basis, list) or component.get("dimension") not in (0, 1, 2, 3) or len(basis) != component["dimension"]:
            raise ValueError("Invalid saved void channel dimensionality.")
        from molecule_editor.crystal.periodic_connectivity import translation_rank_basis

        if translation_rank_basis(basis) != basis:
            raise ValueError("Invalid saved void channel directions.")
        if any(component.get(key) != topology[index - 1][key] for key in ("dimension", "directions")):
            raise ValueError("Saved void winding differs from the periodic grid.")
    expected = {
        "cell_volume": volume, "voxel_volume": voxel_volume,
        "void_volume": int(np.count_nonzero(labels)) * voxel_volume,
        "void_fraction": np.count_nonzero(labels) / labels.size,
    }
    for key, value in expected.items():
        if not np.isclose(record.get(key, -1), value, rtol=1e-10, atol=1e-10):
            raise ValueError("Saved void total volume is inconsistent.")
    if "mesh" in record:
        mesh = record["mesh"]
        if not isinstance(mesh, dict):
            raise ValueError("Invalid saved void mesh.")
        points = np.asarray(mesh.get("points"), dtype=float).reshape(-1, 3)
        triangles = np.asarray(mesh.get("triangles")).reshape(-1, 3)
        if (not np.isfinite(points).all() or len(triangles) > MAX_MESH_TRIANGLES
                or triangles.size and (not np.issubdtype(triangles.dtype, np.integer)
                                       or triangles.min() < 0 or triangles.max() >= len(points))):
            raise ValueError("Invalid saved void mesh geometry.")
        if record.get("mesh_component") != record["settings"].get("selected_component"):
            raise ValueError("Saved void mesh component differs from its display selection.")
    if molecule is not None:
        normalized = _settings(record.get("settings"), molecule)
        if normalized["grid_resolution"] != labels.shape[0] or len(set(labels.shape)) != 1:
            raise ValueError("Saved void grid differs from the calculation resolution.")
        if (normalized["selected_component"] is not None
                and normalized["selected_component"] > len(components)):
            raise ValueError("Saved void selection references an absent component.")
        if record.get("adopted_sites") != _selected_sites(molecule.metadata["crystal_structure"], record["settings"]):
            raise ValueError("Saved void atom selection differs from the source policies.")
        if record.get("target") != field_structure_identity(molecule):
            raise ValueError("The saved void analysis targets a different CIF structure.")
        if not np.allclose(cell, molecule.metadata["crystal_structure"].cell.frac_to_cart, atol=1e-10, rtol=0):
            raise ValueError("The saved void unit cell differs from its source.")
    return _copy(record)
