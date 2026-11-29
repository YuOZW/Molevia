"""Distance and area analysis of declared external Hirshfeld surface meshes."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from itertools import product
import json
from math import prod

import numpy as np
from scipy.spatial import cKDTree

from molecule_editor.core.parser_progress import check_parser_cancelled, report_parser_progress
from molecule_editor.crystal.external_field import field_structure_identity
from molecule_editor.crystal.figure_state import display_instance_ids


MAX_ENVIRONMENT_ATOMS = 500_000
MAX_FINGERPRINT_BINS = 512
TIE_TOLERANCE_ANGSTROM = 1e-10
DEFAULT_D_NORM_RANGE = (-.5, 1.0)


def _finite_array(value, shape, name):
    data = np.asarray(value, dtype=float)
    if data.shape != shape or not np.isfinite(data).all():
        raise ValueError(f"Invalid Hirshfeld {name}.")
    return data


def _manifest(layer):
    declaration = (layer.get("source_details") or {}).get("declared_metadata") or {}
    manifest = declaration.get("hirshfeld") or {}
    return deepcopy(manifest) if isinstance(manifest, dict) else {}


def _declaration_issues(manifest):
    issues = []
    if not isinstance(manifest, dict):
        return ["The Hirshfeld declaration must be an object."]
    if manifest.get("definition") != "promolecule/procrystal" or manifest.get("isovalue") != .5:
        issues.append("The declared surface must use the promolecule/procrystal density ratio at 0.5.")
    for key in ("density_model", "density_source", "software", "software_version"):
        if not isinstance(manifest.get(key), str) or not manifest[key].strip():
            issues.append(f"Missing Hirshfeld declaration {key}.")
    resolution = manifest.get("resolution")
    if (not isinstance(resolution, (str, dict, int, float)) or not resolution
            or isinstance(resolution, (int, float)) and (not np.isfinite(resolution) or resolution <= 0)):
        issues.append("Missing Hirshfeld declaration resolution.")
    return issues


def _manifest_issues(layer, molecule, indices, manifest):
    issues = _declaration_issues(manifest)
    crystal = molecule.metadata.get("crystal_structure")
    if crystal is None:
        return issues + ["A source CIF crystal is required."]
    identity = field_structure_identity(molecule)
    declared = layer.get("declared_target") or {}
    if not identity.get("source_sha256") or declared.get("source_sha256") != identity["source_sha256"]:
        issues.append("The declared target CIF SHA-256 must match the current crystal.")
    if declared.get("data_block") != identity.get("data_block"):
        issues.append("The declared target CIF data block must match the current crystal.")
    if declared.get("structure_sha256") and declared["structure_sha256"] != identity.get("structure_sha256"):
        issues.append("The declared target structure SHA-256 differs from the source crystal.")
    cell = layer.get("declared_cell")
    cell = cell.get("frac_to_cart") if isinstance(cell, dict) else cell
    try:
        if not np.allclose(_finite_array(cell, (3, 3), "declared cell"), crystal.cell.frac_to_cart, atol=1e-8, rtol=1e-8):
            issues.append("The declared surface cell differs from the source CIF cell.")
    except (TypeError, ValueError):
        issues.append("A valid declared surface cell is required.")
    identifiers = display_instance_ids(molecule)
    chosen = [identifiers[index] for index in indices]
    declared_instances = manifest.get("target_instances")
    valid_instances = isinstance(declared_instances, list) and all(isinstance(value, str) for value in declared_instances)
    if (not chosen or any(identifier is None for identifier in chosen) or not valid_instances
            or len(declared_instances) != len(set(declared_instances)) or set(declared_instances) != set(chosen)):
        issues.append("The declared target molecule must identify the selected CIF atom images exactly.")
    if layer.get("coordinate_system") == "unknown" or any(issue.get("code") == "external_coordinates_unknown" for issue in layer.get("issues") or ()):
        issues.append("The external surface coordinate registration is unresolved.")
    return issues


def _analysis_settings(manifest):
    environment = manifest.get("environment") or {}
    if not isinstance(environment, dict):
        raise ValueError("Declare the Hirshfeld periodic environment as an object.")
    cutoff = float(environment.get("cutoff_angstrom", 0))
    if not np.isfinite(cutoff) or not 0 < cutoff <= 100:
        raise ValueError("Hirshfeld environment cutoff must be in (0, 100] angstrom.")
    policies = manifest.get("policies") or {}
    if not isinstance(policies, dict):
        raise ValueError("Declare the Hirshfeld atom policies as an object.")
    if (policies.get("hydrogen") not in {"as_cif", "exclude"}
            or policies.get("occupancy") not in {"full_only", "positive"}
            or policies.get("disorder") not in {"ordered_only", "explicit"}):
        raise ValueError("Declare the Hirshfeld hydrogen, occupancy, and disorder policies.")
    selected_sites = environment.get("site_indices")
    if selected_sites is not None and (not isinstance(selected_sites, list)
                                      or any(type(index) is not int or index < 0 for index in selected_sites)):
        raise ValueError("Hirshfeld environment site indices must be nonnegative integers.")
    radii = manifest.get("vdw_radii") or {}
    if not isinstance(radii, dict):
        raise ValueError("Declare the Hirshfeld vdW radii as an object.")
    if not isinstance(radii.get("source"), str) or not radii["source"].strip() or not isinstance(radii.get("values"), dict):
        raise ValueError("Declare the vdW radius table source and values in angstrom.")
    values = {str(key): float(value) for key, value in radii["values"].items()}
    if any(not np.isfinite(value) or value <= 0 for value in values.values()):
        raise ValueError("vdW radii must be positive finite lengths.")
    edges = manifest.get("bin_edges") or {"di": np.linspace(0, 5, 101).tolist(), "de": np.linspace(0, 5, 101).tolist()}
    arrays = []
    for axis in ("di", "de"):
        array = np.asarray(edges.get(axis), dtype=float)
        if (array.ndim != 1 or not 2 <= len(array) <= MAX_FINGERPRINT_BINS + 1
                or not np.isfinite(array).all() or np.any(np.diff(array) <= 0)):
            raise ValueError("Fingerprint bin edges must be finite and strictly increasing.")
        arrays.append(array)
    return cutoff, policies, values, arrays


def _surface_hash(surface):
    geometry = {key: surface[key] for key in ("points", "triangles")}
    return sha256(json.dumps(geometry, allow_nan=False, separators=(",", ":")).encode()).hexdigest()


def _site_allowed(site, index, environment, policies):
    if policies["hydrogen"] == "exclude" and site.element in {"H", "D", "T"}:
        return False
    occupancy = site.occupancy
    if occupancy is None or not np.isfinite(occupancy) or occupancy <= 0:
        return False
    if policies["occupancy"] == "full_only" and not np.isclose(occupancy, 1.0, atol=1e-8, rtol=0):
        return False
    if policies["disorder"] == "ordered_only" and (site.disorder_assembly or site.disorder_group):
        return False
    sites = environment.get("site_indices")
    if sites is not None and index not in sites:
        return False
    return True


def _instance_id(crystal, site, operation, shift):
    metadata = crystal.metadata
    return json.dumps([metadata.get("cif_source_sha256"), metadata.get("data_block"), site, operation, list(shift)],
                      ensure_ascii=False, separators=(",", ":"))


def _outer_environment(molecule, mesh_points, indices, manifest, cutoff, policies, options):
    crystal = molecule.metadata["crystal_structure"]
    matrix = np.asarray(crystal.cell.frac_to_cart)
    inverse = np.asarray(crystal.cell.cart_to_frac)
    fractional = mesh_points @ inverse
    reciprocal_bounds = cutoff * np.linalg.norm(inverse, axis=0)
    low, high = fractional.min(axis=0) - reciprocal_bounds, fractional.max(axis=0) + reciprocal_bounds
    target_positions = np.asarray([molecule.atoms[index].pos() for index in indices])
    target_sites = {molecule.metadata["crystal_instances"][index]["site_index"] for index in indices}
    candidates = []
    environment = manifest["environment"]
    for site_index, site in enumerate(crystal.sites_asym):
        check_parser_cancelled(options, phase="hirshfeld_environment")
        if not _site_allowed(site, site_index, environment, policies):
            continue
        for operation_index, operation in enumerate(crystal.symmetry_ops):
            raw = operation.apply(site.frac)
            start = np.ceil(low - raw - 1e-10).astype(int)
            stop = np.floor(high - raw + 1e-10).astype(int)
            size = prod(max(0, int(b - a + 1)) for a, b in zip(start, stop))
            if size + len(candidates) > MAX_ENVIRONMENT_ATOMS:
                raise ValueError("Hirshfeld periodic environment exceeds its supported atom count.")
            for count, shift in enumerate(product(*(range(int(a), int(b) + 1) for a, b in zip(start, stop)))):
                if count % 2048 == 0:
                    check_parser_cancelled(options, phase="hirshfeld_environment")
                cart = (raw + shift) @ matrix
                if site_index in target_sites and np.any(np.linalg.norm(target_positions - cart, axis=1) <= 1e-7):
                    continue
                candidates.append((site_index, operation_index, shift, cart, site.element))
    candidates.sort(key=lambda row: (row[0], row[1], row[2]))
    # Special-position operators can produce the same physical atom. Keep the
    # first canonical image so ties retain one reproducible atom identity.
    unique, seen = [], set()
    for site, operation, shift, cart, element in candidates:
        key = (site, *np.round(cart, 8))
        if key in seen:
            continue
        seen.add(key)
        unique.append((cart, element, _instance_id(crystal, site, operation, shift)))
    return unique


def _nearest(points, atoms, cutoff, options):
    count = len(points)
    distances = np.full(count, np.nan)
    elements, identifiers = [None] * count, [None] * count
    if not atoms:
        return distances, elements, identifiers
    positions = np.asarray([row[0] for row in atoms])
    tree = cKDTree(positions)
    for start in range(0, count, 2048):
        check_parser_cancelled(options, phase="hirshfeld_distances")
        subset = points[start:start + 2048]
        minimum, nearest = tree.query(subset, distance_upper_bound=np.nextafter(cutoff, np.inf))
        for offset, (distance, chosen) in enumerate(zip(minimum, nearest)):
            if not np.isfinite(distance):
                continue
            ties = tree.query_ball_point(subset[offset], float(distance) + TIE_TOLERANCE_ANGSTROM)
            chosen = min(ties)
            row = start + offset
            distances[row] = np.linalg.norm(subset[offset] - positions[chosen])
            elements[row], identifiers[row] = atoms[chosen][1:]
        report_parser_progress(options, "hirshfeld_distances", current=min(start + 2048, count), total=count, parser="hirshfeld")
    return distances, elements, identifiers


def _nullable(values):
    return [float(value) if np.isfinite(value) else None for value in values]


def _properties(points, inner, outer, cutoff, radii, options):
    di, inside, inside_ids = _nearest(points, inner, np.inf, options)
    de, outside, outside_ids = _nearest(points, outer, cutoff, options)
    dnorm = np.full(len(points), np.nan)
    for index, (first, second) in enumerate(zip(inside, outside)):
        if first in radii and second in radii and np.isfinite(di[index]) and np.isfinite(de[index]):
            dnorm[index] = (di[index] - radii[first]) / radii[first] + (de[index] - radii[second]) / radii[second]
    return {"di": _nullable(di), "de": _nullable(de), "d_norm": _nullable(dnorm),
            "inside_ids": inside_ids, "outside_ids": outside_ids, "pairs": [[a, b] for a, b in zip(inside, outside)]}


def _bins(values, edges):
    array = np.asarray([np.nan if value is None else value for value in values])
    bins = np.searchsorted(edges, array, side="right") - 1
    bins[array == edges[-1]] = len(edges) - 2
    bins[(array < edges[0]) | (array > edges[-1]) | ~np.isfinite(array)] = -1
    return bins


def _fingerprint(properties, areas, edges):
    first, second = (_bins(properties[key], boundary) for key, boundary in zip(("di", "de"), edges))
    histogram = np.zeros((len(edges[0]) - 1, len(edges[1]) - 1))
    pairs = {}
    unclassified = outside_bins = dnorm_unavailable = 0.0
    bins = []
    for index, area in enumerate(areas):
        a, b = int(first[index]), int(second[index])
        bins.append([a, b])
        if properties["d_norm"][index] is None:
            dnorm_unavailable += area
        pair = properties["pairs"][index]
        valid_distances = properties["di"][index] is not None and properties["de"][index] is not None
        valid_ids = properties["inside_ids"][index] is not None and properties["outside_ids"][index] is not None
        if not valid_distances or not valid_ids or not all(pair):
            unclassified += area
            continue
        pair = tuple(pair)
        pairs[pair] = pairs.get(pair, 0.0) + area
        if a < 0 or b < 0:
            outside_bins += area
        else:
            histogram[a, b] += area
    total = float(areas.sum())
    properties.update(areas=areas.tolist(), bin_indices=bins)
    return {"di_edges": edges[0].tolist(), "de_edges": edges[1].tolist(), "area": histogram.tolist(),
            "pairs": [{"inside": a, "outside": b, "area": float(area), "percent": float(area / total * 100)}
                      for (a, b), area in sorted(pairs.items())],
            "total_area": total, "classified_area": total - float(unclassified),
            "unclassified_area": float(unclassified), "outside_bins_area": float(outside_bins),
            "d_norm_unavailable_area": float(dnorm_unavailable),
            "denominator": "all_triangle_area_angstrom_squared", "quadrature": "triangle_centroid",
            "bin_boundary": "left_closed_right_open_final_edge_included"}


def analyze_hirshfeld(layer, molecule, selected_indices, options=None):
    """Analyze a registered external mesh and return a detached display layer."""
    check_parser_cancelled(options, phase="hirshfeld_start")
    result = deepcopy(layer)
    indices = sorted(set(selected_indices))
    if any(type(index) is not int or not 0 <= index < len(molecule.atoms) for index in indices):
        raise ValueError("Selected Hirshfeld atom indices are invalid.")
    manifest = _manifest(layer)
    issues = _manifest_issues(layer, molecule, indices, manifest)
    analysis = {"schema_version": 1, "status": "unverified", "manifest": manifest,
                "diagnostics": issues, "display_range": list(DEFAULT_D_NORM_RANGE),
                "selection": {"triangles": [], "bins": [], "pair": None}}
    result["hirshfeld"] = analysis
    if issues:
        return result
    try:
        cutoff, policies, radii, edges = _analysis_settings(manifest)
    except (TypeError, ValueError) as exc:
        analysis["diagnostics"].append(str(exc))
        return result
    crystal = molecule.metadata["crystal_structure"]
    records = molecule.metadata["crystal_instances"]
    if (policies["disorder"] == "explicit" and any(site.disorder_group or site.disorder_assembly for site in crystal.sites_asym)
            and not isinstance(manifest["environment"].get("site_indices"), list)):
        analysis["diagnostics"].append("Explicit disorder requires the adopted environment site indices.")
        return result
    if any(not _site_allowed(crystal.sites_asym[records[index]["site_index"]], records[index]["site_index"], manifest["environment"], policies)
           for index in indices):
        analysis["diagnostics"].append("The selected molecule conflicts with the declared atom policies.")
        return result
    surface = layer.get("surface") or {}
    if not surface.get("points") or not surface.get("triangles"):
        analysis["diagnostics"].append("A nonempty registered triangle surface is required.")
        return result
    points = np.asarray(surface["points"], dtype=float).reshape(-1, 3)
    triangles = np.asarray(surface["triangles"], dtype=np.int64).reshape(-1, 3)
    vertices = points[triangles]
    areas = np.linalg.norm(np.cross(vertices[:, 1] - vertices[:, 0], vertices[:, 2] - vertices[:, 0]), axis=1) / 2
    if not np.isfinite(points).all() or not np.isfinite(areas).all() or areas.sum() <= 0:
        analysis["diagnostics"].append("Hirshfeld surface must have finite coordinates and positive area.")
        return result
    ids = display_instance_ids(molecule)
    inner = [(np.asarray(molecule.atoms[index].pos()), molecule.atoms[index].symbol, ids[index]) for index in indices]
    inner.sort(key=lambda row: row[2])
    outer = _outer_environment(molecule, points, indices, manifest, cutoff, policies, options)
    point_properties = _properties(points, inner, outer, cutoff, radii, options)
    triangle_properties = _properties(vertices.mean(axis=1), inner, outer, cutoff, radii, options)
    fingerprint = _fingerprint(triangle_properties, areas, edges)
    analysis.update(status="verified", point_properties=point_properties, triangle_properties=triangle_properties,
                    fingerprint=fingerprint, target_instances=[ids[index] for index in indices],
                    environment_atom_count=len(outer), tie_tolerance_angstrom=TIE_TOLERANCE_ANGSTROM,
                    tie_policy="first_canonical_atom_image", distance_unit="angstrom", d_norm_unit="dimensionless",
                    surface_sha256=_surface_hash(surface),
                    registration={"target": field_structure_identity(molecule),
                                  "declared_target": deepcopy(layer.get("declared_target")),
                                  "declared_cell": deepcopy(layer.get("declared_cell")),
                                  "site_count": len(crystal.sites_asym), "operation_count": len(crystal.symmetry_ops)})
    if fingerprint["unclassified_area"]:
        analysis["diagnostics"].append("Some surface area has no valid nearest-atom distance or identity; it remains in the total-area denominator.")
    if fingerprint["d_norm_unavailable_area"]:
        analysis["diagnostics"].append("Some surface area has an unavailable normalized distance; valid unnormalized distances remain in the fingerprint.")
    validate_hirshfeld(analysis, surface, layer=layer, molecule=molecule)
    return result


def _validate_registration(record, *, layer=None, molecule=None):
    registration = record.get("registration")
    if not isinstance(registration, dict):
        raise ValueError("Hirshfeld source registration is missing.")
    target = registration.get("target")
    declared = registration.get("declared_target")
    if not isinstance(target, dict) or not isinstance(declared, dict):
        raise ValueError("Invalid Hirshfeld target registration.")
    for key in ("source_sha256", "structure_sha256"):
        digest = target.get(key)
        if (not isinstance(digest, str) or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest)):
            raise ValueError("Invalid Hirshfeld target hash.")
    if not isinstance(target.get("data_block"), str) or not target["data_block"]:
        raise ValueError("Hirshfeld target data block is missing.")
    if (declared.get("source_sha256") != target["source_sha256"] or declared.get("data_block") != target["data_block"]
            or declared.get("structure_sha256") and declared["structure_sha256"] != target["structure_sha256"]):
        raise ValueError("Hirshfeld declared target identity differs from its registered crystal.")
    cell = registration.get("declared_cell")
    cell = cell.get("frac_to_cart") if isinstance(cell, dict) else cell
    cell = _finite_array(cell, (3, 3), "registered cell")
    if abs(np.linalg.det(cell)) < 1e-12:
        raise ValueError("Invalid Hirshfeld registered cell.")
    counts = (registration.get("site_count"), registration.get("operation_count"))
    if any(type(value) is not int or value <= 0 for value in counts):
        raise ValueError("Hirshfeld source atom or symmetry counts are invalid.")
    instances = record.get("target_instances")
    declared_instances = record["manifest"].get("target_instances")
    if (not isinstance(instances, list) or not instances or not all(isinstance(value, str) for value in instances)
            or len(set(instances)) != len(instances) or not isinstance(declared_instances, list)
            or not all(isinstance(value, str) for value in declared_instances)
            or len(set(declared_instances)) != len(declared_instances) or set(instances) != set(declared_instances)):
        raise ValueError("Hirshfeld target atom images differ from their declaration.")

    def validate_identifier(identifier):
        try:
            data = json.loads(identifier)
        except (TypeError, ValueError) as exc:
            raise ValueError("Invalid Hirshfeld atom image identifier.") from exc
        if (not isinstance(data, list) or len(data) != 5 or data[0] != target["source_sha256"]
                or data[1] != target["data_block"] or type(data[2]) is not int or not 0 <= data[2] < counts[0]
                or type(data[3]) is not int or not 0 <= data[3] < counts[1]
                or not isinstance(data[4], list) or len(data[4]) != 3 or any(type(value) is not int for value in data[4])):
            raise ValueError("Hirshfeld atom image identity is incompatible with its registered source.")

    for identifier in instances:
        validate_identifier(identifier)
    for key in ("point_properties", "triangle_properties"):
        properties = record.get(key) or {}
        for direction in ("inside_ids", "outside_ids"):
            for identifier in properties.get(direction) or ():
                if identifier is None:
                    continue
                validate_identifier(identifier)
                if direction == "inside_ids" and identifier not in instances:
                    raise ValueError("Hirshfeld interior nucleus is outside its selected target.")
                if direction == "outside_ids" and identifier in instances:
                    raise ValueError("Hirshfeld exterior nucleus belongs to its selected target.")
    if layer is not None:
        if (layer.get("declared_target") != registration["declared_target"]
                or layer.get("declared_cell") != registration["declared_cell"]
                or _manifest(layer) != record["manifest"]):
            raise ValueError("Hirshfeld source declarations changed after analysis.")
    if molecule is not None:
        if target != field_structure_identity(molecule):
            raise ValueError("Hirshfeld analysis target differs from the current source crystal.")
        crystal = molecule.metadata.get("crystal_structure")
        if crystal is None or not np.allclose(cell, crystal.cell.frac_to_cart, atol=1e-8, rtol=1e-8):
            raise ValueError("Hirshfeld analysis cell differs from the current source crystal.")


def validate_hirshfeld(record, surface, *, layer=None, molecule=None):
    """Validate persisted analysis sizes, selected references, and area totals."""
    if not isinstance(record, dict) or record.get("schema_version") != 1 or record.get("status") not in {"verified", "unverified"}:
        raise ValueError("Unsupported Hirshfeld analysis record.")
    if record["status"] == "unverified":
        return
    declaration_issues = _declaration_issues(record.get("manifest"))
    if declaration_issues:
        raise ValueError(" ".join(declaration_issues))
    cutoff, _, radii, declared_edges = _analysis_settings(record["manifest"])
    _validate_registration(record, layer=layer, molecule=molecule)
    if record.get("distance_unit") != "angstrom" or record.get("d_norm_unit") != "dimensionless":
        raise ValueError("Hirshfeld analysis units are invalid.")
    display_range = _finite_array(record.get("display_range"), (2,), "display range")
    if display_range[0] >= display_range[1]:
        raise ValueError("Hirshfeld display range must be increasing.")
    if record.get("surface_sha256") != _surface_hash(surface):
        raise ValueError("Hirshfeld analysis refers to a different surface geometry.")
    points, triangles = len(surface["points"]), len(surface["triangles"])
    for name, count in (("point_properties", points), ("triangle_properties", triangles)):
        values = record.get(name) or {}
        for key in ("di", "de", "d_norm", "inside_ids", "outside_ids", "pairs"):
            if not isinstance(values.get(key), list) or len(values[key]) != count:
                raise ValueError("Hirshfeld surface property size mismatch.")
        for key in ("di", "de", "d_norm"):
            if any(value is not None and (type(value) not in (int, float) or not np.isfinite(value)) for value in values[key]):
                raise ValueError("Invalid Hirshfeld numeric property.")
        for index, pair in enumerate(values["pairs"]):
            if (not isinstance(pair, list) or len(pair) != 2
                    or any(value is not None and not isinstance(value, str) for value in pair)):
                raise ValueError("Invalid Hirshfeld element pair.")
            di, de, dnorm = values["di"][index], values["de"][index], values["d_norm"][index]
            if ((di is None) != (values["inside_ids"][index] is None)
                    or (de is None) != (values["outside_ids"][index] is None)
                    or (di is not None and di < 0) or (de is not None and not 0 <= de <= cutoff + TIE_TOLERANCE_ANGSTROM)):
                raise ValueError("Hirshfeld distances and nearest atom identities are inconsistent.")
            expected_dnorm = None
            if di is not None and de is not None and pair[0] in radii and pair[1] in radii:
                expected_dnorm = (di - radii[pair[0]]) / radii[pair[0]] + (de - radii[pair[1]]) / radii[pair[1]]
            if ((dnorm is None) != (expected_dnorm is None)
                    or dnorm is not None and not np.isclose(dnorm, expected_dnorm, rtol=1e-10, atol=1e-10)):
                raise ValueError("Hirshfeld normalized distances differ from their declared radius model.")
    sampling = record["triangle_properties"]
    areas = _finite_array(sampling.get("areas"), (triangles,), "triangle areas")
    mesh_points = np.asarray(surface["points"], dtype=float)
    vertices = mesh_points[np.asarray(surface["triangles"], dtype=int)]
    actual_areas = np.linalg.norm(np.cross(vertices[:, 1] - vertices[:, 0], vertices[:, 2] - vertices[:, 0]), axis=1) / 2
    if not np.allclose(areas, actual_areas, rtol=1e-10, atol=1e-10):
        raise ValueError("Hirshfeld area weights differ from the surface geometry.")
    if np.any(areas < 0) or areas.sum() <= 0:
        raise ValueError("Invalid Hirshfeld area weights.")
    histogram = record.get("fingerprint") or {}
    first, second = np.asarray(histogram.get("di_edges")), np.asarray(histogram.get("de_edges"))
    if (first.ndim != 1 or second.ndim != 1 or min(len(first), len(second)) < 2
            or max(len(first), len(second)) > MAX_FINGERPRINT_BINS + 1
            or not np.isfinite(first).all() or not np.isfinite(second).all()
            or np.any(np.diff(first) <= 0) or np.any(np.diff(second) <= 0)):
        raise ValueError("Invalid Hirshfeld fingerprint edges.")
    bins = _finite_array(histogram.get("area"), (len(first) - 1, len(second) - 1), "fingerprint areas")
    if not np.array_equal(first, declared_edges[0]) or not np.array_equal(second, declared_edges[1]):
        raise ValueError("Hirshfeld fingerprint bins differ from their declaration.")
    total = float(histogram.get("total_area", 0))
    unclassified, outside = float(histogram.get("unclassified_area", -1)), float(histogram.get("outside_bins_area", -1))
    if (not np.isclose(areas.sum(), total, rtol=1e-10, atol=1e-10) or min(unclassified, outside) < 0
            or np.any(bins < 0) or not np.isclose(bins.sum() + unclassified + outside, total, rtol=1e-10, atol=1e-10)):
        raise ValueError("Hirshfeld area accounting does not conserve surface area.")
    expected_properties = deepcopy(sampling)
    expected = _fingerprint(expected_properties, areas, (first, second))
    if (not np.allclose(bins, expected["area"], rtol=1e-10, atol=1e-10)
            or not np.isclose(unclassified, expected["unclassified_area"], rtol=1e-10, atol=1e-10)
            or not np.isclose(outside, expected["outside_bins_area"], rtol=1e-10, atol=1e-10)
            or sampling.get("bin_indices") != expected_properties["bin_indices"]
            or histogram.get("pairs") != expected["pairs"]):
        raise ValueError("Hirshfeld fingerprint differs from its sampled surface properties.")
    if (not np.isclose(histogram.get("d_norm_unavailable_area", -1), expected["d_norm_unavailable_area"], rtol=1e-10, atol=1e-10)
            or not np.isclose(histogram.get("classified_area", -1), expected["classified_area"], rtol=1e-10, atol=1e-10)):
        raise ValueError("Hirshfeld classification area totals are invalid.")
    selection = record.get("selection") or {}
    if any(type(index) is not int or not 0 <= index < triangles for index in selection.get("triangles", [])):
        raise ValueError("Invalid Hirshfeld selected triangle.")
    for pair in selection.get("bins", []):
        if not isinstance(pair, list) or len(pair) != 2 or any(type(value) is not int for value in pair) or not (0 <= pair[0] < len(first) - 1 and 0 <= pair[1] < len(second) - 1):
            raise ValueError("Invalid Hirshfeld selected bin.")
    selected_pair = selection.get("pair")
    if selected_pair is not None and (not isinstance(selected_pair, list) or len(selected_pair) != 2
                                      or not all(isinstance(value, str) for value in selected_pair)
                                      or not any([pair["inside"], pair["outside"]] == selected_pair for pair in histogram["pairs"])):
        raise ValueError("Invalid Hirshfeld selected element pair.")
