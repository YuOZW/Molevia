"""Explicit coordination geometry and finite presentations of periodic nets."""

from copy import deepcopy
from itertools import product
import json
import uuid

import numpy as np
from scipy.spatial import ConvexHull

from molecule_editor.core.parser_progress import check_parser_cancelled, report_parser_progress
from molecule_editor.crystal.display_connectivity import _reported_site_position, _same_disorder_exclusion
from molecule_editor.crystal.external_field import field_structure_identity
from molecule_editor.crystal.figure_state import display_instance_ids
from molecule_editor.crystal.models import CrystalAtomInstance
from molecule_editor.crystal.periodic_connectivity import periodic_graph_components


MAX_COORDINATION_IMAGES = 100_000
TOLERANCE = 1e-7


def _image_id(crystal, site, fraction):
    for index, operation in enumerate(crystal.symmetry_ops):
        delta = np.asarray(fraction) - operation.apply(crystal.sites_asym[site].frac)
        shift = np.rint(delta).astype(int)
        if np.allclose(delta, shift, atol=TOLERANCE, rtol=0):
            return json.dumps([crystal.metadata.get("cif_source_sha256"), crystal.metadata.get("data_block"),
                               site, index, shift.tolist()], ensure_ascii=False, separators=(",", ":"))
    raise ValueError("The coordination image cannot be mapped to a source symmetry operation.")


def _image(crystal, identifier):
    try:
        parts = json.loads(identifier)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid coordination atom-image ID.") from exc
    if (not isinstance(parts, list) or len(parts) != 5
            or parts[:2] != [crystal.metadata.get("cif_source_sha256"), crystal.metadata.get("data_block")]
            or type(parts[2]) is not int or not 0 <= parts[2] < len(crystal.sites_asym)
            or type(parts[3]) is not int or not 0 <= parts[3] < len(crystal.symmetry_ops)
            or not isinstance(parts[4], list) or len(parts[4]) != 3 or any(type(v) is not int for v in parts[4])):
        raise ValueError("Coordination atom image does not belong to the source CIF.")
    site = parts[2]
    frac = crystal.symmetry_ops[parts[3]].apply(crystal.sites_asym[site].frac) + parts[4]
    return {"id": _image_id(crystal, site, frac), "site_index": site,
            "element": crystal.sites_asym[site].element, "fractional": frac.tolist(),
            "position": (frac @ crystal.cell.frac_to_cart).tolist()}


def _settings(molecule, supplied):
    values = deepcopy(supplied or {})
    ids = display_instance_ids(molecule)
    indices = values.pop("selected_indices", [])
    if indices:
        if any(type(index) is not int or not 0 <= index < len(ids) or ids[index] is None for index in indices):
            raise ValueError("Select valid crystal atom images for coordination.")
        values.setdefault("center_ids", [ids[indices[0]]])
        values.setdefault("ligand_ids", [ids[index] for index in indices[1:]])
    defaults = {"center_ids": [], "ligand_ids": [], "excluded_ligand_ids": [], "include_reported": True,
                "geometric_cutoff": None, "ligand_elements": [], "include_manual": True, "expansion_cells": 0,
                "visible": True, "opacity": .42, "show_network": True}
    settings = {**defaults, **values}
    for key in ("center_ids", "ligand_ids", "excluded_ligand_ids", "ligand_elements"):
        if not isinstance(settings[key], list) or any(not isinstance(value, str) for value in settings[key]):
            raise ValueError(f"Coordination {key} must be a list of strings.")
    if not settings["center_ids"]:
        raise ValueError("Choose at least one coordination center.")
    cutoff = settings["geometric_cutoff"]
    if cutoff is not None and (type(cutoff) not in (int, float) or not np.isfinite(cutoff) or not 0 < cutoff <= 20):
        raise ValueError("Coordination candidate cutoff must be in (0, 20] angstrom.")
    if type(settings["expansion_cells"]) is not int or not 0 <= settings["expansion_cells"] <= 2:
        raise ValueError("Coordination network expansion must be in 0..2 cells.")
    if type(settings["opacity"]) not in (int, float) or not np.isfinite(settings["opacity"]) or not 0 <= settings["opacity"] <= 1:
        raise ValueError("Coordination opacity must be in 0..1.")
    for key in ("include_reported", "include_manual", "visible", "show_network"):
        if type(settings[key]) is not bool:
            raise ValueError("Coordination switches must be boolean.")
    return settings


def _reported_edges(crystal, issues, options):
    labels = {}
    for index, site in enumerate(crystal.sites_asym):
        labels.setdefault(site.label, []).append(index)
    edges = []
    for index, report in enumerate(crystal.geom_bonds):
        check_parser_cancelled(options, phase="coordination_reports")
        first, second = labels.get(report.label1, []), labels.get(report.label2, [])
        if len(first) != 1 or len(second) != 1:
            issues.append({"code": "coordination_report_unresolved", "message": f"Bond report {index} has missing or ambiguous atom labels."})
            continue
        a = _reported_site_position(crystal, first[0], report.site_symmetry_1)
        b = _reported_site_position(crystal, second[0], report.site_symmetry_2)
        if a is None or b is None:
            issues.append({"code": "coordination_report_unresolved", "message": f"Bond report {index} has an unresolved symmetry code."})
            continue
        for operation in crystal.symmetry_ops:
            edges.append((first[0], operation.apply(a), second[0], operation.apply(b),
                          {"source": "cif_reported", "report_index": index,
                           "symmetry_1": report.site_symmetry_1, "symmetry_2": report.site_symmetry_2,
                           "reported_distance": report.distance}))
    return edges


def _manual_edges(crystal, centers, ligands):
    edges = []
    for center in centers:
        for ligand in ligands:
            for operation in crystal.symmetry_ops:
                edges.append((center["site_index"], operation.apply(center["fractional"]),
                              ligand["site_index"], operation.apply(ligand["fractional"]),
                              {"source": "manual"}))
    return edges


def _candidate_edges(crystal, centers, settings, options):
    cutoff = settings["geometric_cutoff"]
    if cutoff is None:
        return []
    extent = cutoff * np.linalg.norm(crystal.cell.cart_to_frac, axis=0)
    edges = []
    for center in centers:
        cf = np.asarray(center["fractional"])
        for site_index, site in enumerate(crystal.sites_asym):
            check_parser_cancelled(options, phase="coordination_candidates")
            if settings["ligand_elements"] and site.element not in settings["ligand_elements"]:
                continue
            if site.occupancy <= 0:
                continue
            for operation in crystal.symmetry_ops:
                base = operation.apply(site.frac)
                lo = np.ceil(cf - extent - base - TOLERANCE).astype(int)
                hi = np.floor(cf + extent - base + TOLERANCE).astype(int)
                count = int(np.prod(np.maximum(0, hi - lo + 1)))
                if len(edges) + count > MAX_COORDINATION_IMAGES:
                    raise ValueError("Coordination candidate search exceeds the supported size.")
                for shift in product(*(range(a, b + 1) for a, b in zip(lo, hi))):
                    fraction = base + shift
                    distance = np.linalg.norm((fraction - cf) @ crystal.cell.frac_to_cart)
                    if TOLERANCE < distance <= cutoff + TOLERANCE:
                        if _disorder_conflict(crystal, center["id"], _image_id(crystal, site_index, fraction)):
                            continue
                        for equivalent in crystal.symmetry_ops:
                            edges.append((center["site_index"], equivalent.apply(cf), site_index,
                                          equivalent.apply(fraction), {"source": "geometric", "cutoff_angstrom": cutoff}))
                            if len(edges) > MAX_COORDINATION_IMAGES:
                                raise ValueError("Coordination candidate search exceeds the supported size.")
    return edges


def _disorder_conflict(crystal, first_id, second_id):
    def instance(identifier):
        _, _, site_index, operation, shift = json.loads(identifier)
        site = crystal.sites_asym[site_index]
        return CrystalAtomInstance(site_index, operation, tuple(shift), np.zeros(3), np.zeros(3),
                                   site.element, site.label, disorder_assembly=site.disorder_assembly,
                                   disorder_group=site.disorder_group)
    return _same_disorder_exclusion(instance(first_id), instance(second_id))


def _compatible_edges(crystal, edges, issues, options):
    accepted = []
    diagnosed = set()
    for index, edge in enumerate(edges):
        if index % 256 == 0:
            check_parser_cancelled(options, phase="coordination_disorder")
        site_a, a, site_b, b, evidence = edge
        first, second = _image_id(crystal, site_a, a), _image_id(crystal, site_b, b)
        if _disorder_conflict(crystal, first, second):
            key = (first, second, evidence["source"], evidence.get("report_index"))
            if key not in diagnosed:
                issues.append({"code": "coordination_disorder_incompatible",
                               "message": "Coordination candidate joins mutually exclusive disorder groups in one local assembly.",
                               "first_id": first, "second_id": second, "evidence": deepcopy(evidence)})
                diagnosed.add(key)
            continue
        accepted.append(edge)
    return accepted


def _wrapped(fraction):
    fraction = np.asarray(fraction)
    shift = np.floor(fraction + TOLERANCE).astype(int)
    wrapped = fraction - shift
    wrapped[np.abs(wrapped) < TOLERANCE] = 0
    return wrapped, shift


def _edge_signature(site_a, a, site_b, b):
    def normalize(first, start, second, end):
        wrapped, shift = _wrapped(start)
        return (first, *np.rint(wrapped / TOLERANCE).astype(int),
                second, *np.rint((np.asarray(end) - shift) / TOLERANCE).astype(int))
    return min(normalize(site_a, a, site_b, b), normalize(site_b, b, site_a, a))


def _network(crystal, source_edges, settings, options):
    nodes, lookup, edges = [], {}, {}

    def node(site, fraction):
        wrapped, shift = _wrapped(fraction)
        key = (site, *np.rint(wrapped / TOLERANCE).astype(int))
        if key not in lookup:
            lookup[key] = len(nodes)
            nodes.append({"id": _image_id(crystal, site, wrapped), "site_index": site, "fractional": wrapped.tolist()})
        return lookup[key], shift

    for index, (site_a, frac_a, site_b, frac_b, evidence) in enumerate(source_edges):
        if index % 256 == 0:
            check_parser_cancelled(options, phase="coordination_network")
        first, shift_a = node(site_a, frac_a)
        second, shift_b = node(site_b, frac_b)
        shift = tuple(int(v) for v in shift_b - shift_a)
        if first == second and not any(shift):
            continue
        direct = (first, second, shift)
        reverse = (second, first, tuple(-v for v in shift))
        key = min(direct, reverse)
        if key not in edges:
            edges[key] = {"first": key[0], "second": key[1], "cell_shift": list(key[2]), "evidence": []}
        if evidence not in edges[key]["evidence"]:
            edges[key]["evidence"].append(evidence)
    rows = list(edges.values())
    components = periodic_graph_components(len(nodes), [(edge["first"], edge["second"], edge["cell_shift"])
                                                       for edge in rows], options=options)
    center_keys = set()
    for identifier in settings["center_ids"]:
        center = _image(crystal, identifier)
        fraction, _ = _wrapped(center["fractional"])
        center_keys.add((center["site_index"], *np.rint(fraction / TOLERANCE).astype(int)))
    center_nodes = {index for key, index in lookup.items() if key in center_keys}
    retained = {node for component in components if center_nodes.intersection(component["nodes"])
                for node in component["nodes"]}
    remap = {old: new for new, old in enumerate(sorted(retained))}
    nodes = [nodes[index] for index in sorted(retained)]
    rows = [{**edge, "first": remap[edge["first"]], "second": remap[edge["second"]]} for edge in rows
            if edge["first"] in retained and edge["second"] in retained]
    components = periodic_graph_components(len(nodes), [(edge["first"], edge["second"], edge["cell_shift"])
                                                       for edge in rows], options=options)
    segments = []
    radius = settings["expansion_cells"]
    primary = _image(crystal, settings["center_ids"][0])
    _, anchor = _wrapped(primary["fractional"])
    cells = list(product(range(-radius, radius + 1), repeat=3))
    if len(cells) * len(rows) > MAX_COORDINATION_IMAGES:
        raise ValueError("Coordination network display exceeds the supported edge count.")
    for cell in cells:
        for edge in rows:
            a = np.asarray(nodes[edge["first"]]["fractional"]) + cell + anchor
            b = np.asarray(nodes[edge["second"]]["fractional"]) + cell + anchor + edge["cell_shift"]
            segments.append([(a @ crystal.cell.frac_to_cart).tolist(), (b @ crystal.cell.frac_to_cart).tolist()])
    return {"nodes": nodes, "edges": rows, "components": components, "anchor": anchor.tolist(), "display_edges": segments}


def _polyhedron(positions):
    points = np.asarray(positions, dtype=float).reshape(-1, 3)
    empty = {"points": points.tolist(), "triangles": []}
    if len(points) < 2:
        return "insufficient", empty
    centered = points - points.mean(axis=0)
    _, singular, vectors = np.linalg.svd(centered, full_matrices=False)
    threshold = max(1.0, singular[0]) * 1e-9
    rank = int(np.count_nonzero(singular > threshold))
    if rank < 2:
        return "linear", empty
    if rank == 2:
        projected = centered @ vectors[:2].T
        hull = ConvexHull(projected)
        order = hull.vertices
        triangles = [[int(order[0]), int(order[index]), int(order[index + 1])] for index in range(1, len(order) - 1)]
        return "planar", {"points": points.tolist(), "triangles": triangles}
    hull = ConvexHull(points)
    return "polyhedron", {"points": points.tolist(), "triangles": hull.simplices.tolist()}


def build_coordination(molecule, settings=None, *, options=None):
    """Resolve explicit coordination and retain evidence on each accepted edge."""
    check_parser_cancelled(options, phase="coordination_start")
    crystal = molecule.metadata.get("crystal_structure")
    if crystal is None:
        raise ValueError("Choose a CIF crystal for coordination analysis.")
    settings = _settings(molecule, settings)
    centers = [_image(crystal, identifier) for identifier in settings["center_ids"]]
    manual = [_image(crystal, identifier) for identifier in settings["ligand_ids"]]
    centers = list({row["id"]: row for row in centers}.values())
    manual = list({row["id"]: row for row in manual}.values())
    settings["center_ids"] = [row["id"] for row in centers]
    settings["ligand_ids"] = [row["id"] for row in manual]
    excluded = {_image(crystal, identifier)["id"] for identifier in settings["excluded_ligand_ids"]}
    issues = []
    source_edges = _reported_edges(crystal, issues, options) if settings["include_reported"] else []
    if settings["include_manual"]:
        source_edges.extend(_manual_edges(crystal, centers, manual))
    source_edges.extend(_candidate_edges(crystal, centers, settings, options))
    source_edges = _compatible_edges(crystal, source_edges, issues, options)
    filtered_edges = []
    excluded_edges = set()
    resolved = []
    for index, center in enumerate(centers):
        ligands = {}
        cf = np.asarray(center["fractional"])
        for site_a, frac_a, site_b, frac_b, evidence in source_edges:
            for first, a, second, b in ((site_a, frac_a, site_b, frac_b), (site_b, frac_b, site_a, frac_a)):
                if first != center["site_index"]:
                    continue
                shift = cf - a
                if not np.allclose(shift, np.rint(shift), atol=TOLERANCE, rtol=0):
                    continue
                ligand = _image(crystal, _image_id(crystal, second, b + np.rint(shift)))
                if ligand["id"] in excluded:
                    for operation in crystal.symmetry_ops:
                        excluded_edges.add(_edge_signature(first, operation.apply(cf), second,
                                                           operation.apply(ligand["fractional"])))
                    continue
                distance = float(np.linalg.norm(np.asarray(ligand["position"]) - center["position"]))
                if distance <= TOLERANCE:
                    continue
                row = ligands.setdefault(ligand["id"], {**ligand, "distance": distance, "evidence": [], "reports": []})
                if evidence["source"] not in row["evidence"]:
                    row["evidence"].append(evidence["source"])
                if evidence not in row["reports"]:
                    row["reports"].append(evidence)
                filtered_edges.append((first, cf, second, np.asarray(ligand["fractional"]), evidence))
        ordered = sorted(ligands.values(), key=lambda row: row["id"])
        geometry, mesh = _polyhedron([row["position"] for row in ordered])
        if geometry in {"linear", "insufficient"}:
            issues.append({"code": "coordination_degenerate", "message": f"Center {center['id']} has {geometry} ligand geometry."})
        resolved.append({**center, "ligands": ordered, "coordination_number": len(ordered), "geometry": geometry,
                         "mesh": mesh, "edges": [[center["position"], row["position"]] for row in ordered]})
        report_parser_progress(options, "coordination_centers", current=index + 1, total=len(centers), parser="coordination")
    # Retain linker bonds across the selected centers' complete source components.
    symmetry_edges = []
    for index, (site_a, a, site_b, b, evidence) in enumerate(source_edges + filtered_edges):
        if index % 256 == 0:
            check_parser_cancelled(options, phase="coordination_symmetry")
        for operation in crystal.symmetry_ops:
            first, second = operation.apply(a), operation.apply(b)
            if _edge_signature(site_a, first, site_b, second) not in excluded_edges:
                symmetry_edges.append((site_a, first, site_b, second, evidence))
            if len(symmetry_edges) > MAX_COORDINATION_IMAGES:
                raise ValueError("Coordination source network exceeds the supported edge count.")
    symmetry_edges = _compatible_edges(crystal, symmetry_edges, issues, options)
    network = _network(crystal, symmetry_edges, settings, options)
    layer = {"schema_version": 1, "kind": "coordination", "id": str(uuid.uuid4()), "name": "Coordination",
             "target": field_structure_identity(molecule), "settings": settings, "cell": crystal.cell.frac_to_cart.tolist(),
             "centers": resolved, "network": network, "issues": issues}
    validate_coordination(layer, molecule=molecule)
    return layer


def validate_coordination(record, molecule=None):
    """Check embedded numerical geometry and optional current-source identity."""
    if (not isinstance(record, dict) or record.get("schema_version") != 1 or record.get("kind") != "coordination"
            or not isinstance(record.get("id"), str) or not isinstance(record.get("name"), str)):
        raise ValueError("Invalid saved coordination layer.")
    if not isinstance(record.get("settings"), dict) or not isinstance(record.get("target"), dict):
        raise ValueError("Saved coordination settings and target are required.")
    if molecule is not None:
        if record.get("target") != field_structure_identity(molecule):
            raise ValueError("Saved coordination source does not match the current CIF.")
        _settings(molecule, record.get("settings"))
    cell = np.asarray(record.get("cell"), dtype=float)
    if cell.shape != (3, 3) or not np.isfinite(cell).all() or abs(np.linalg.det(cell)) <= 1e-12:
        raise ValueError("Invalid coordination lattice.")
    centers = record.get("centers")
    if not isinstance(centers, list) or len(centers) != len(record["settings"]["center_ids"]):
        raise ValueError("Saved coordination centers are invalid.")
    for center in centers:
        if molecule is not None:
            source_center = _image(molecule.metadata["crystal_structure"], center["id"])
            if any(source_center[key] != center[key] for key in ("site_index", "element", "fractional", "position")):
                raise ValueError("Saved coordination center differs from its source atom image.")
        ligands = center["ligands"]
        if center["coordination_number"] != len(ligands) or len({row["id"] for row in ligands}) != len(ligands):
            raise ValueError("Saved coordination count or ligand identity is invalid.")
        positions = np.asarray([row["position"] for row in ligands], dtype=float).reshape(-1, 3)
        if not np.isfinite(positions).all():
            raise ValueError("Saved coordination positions must be finite.")
        geometry, mesh = _polyhedron(positions)
        if center["geometry"] != geometry or center["mesh"] != mesh:
            raise ValueError("Saved coordination mesh differs from its ligands.")
        for ligand in ligands:
            if not ligand["evidence"] or any(value not in {"manual", "cif_reported", "geometric"} for value in ligand["evidence"]):
                raise ValueError("Saved coordination ligand evidence is invalid.")
            if molecule is not None:
                source_ligand = _image(molecule.metadata["crystal_structure"], ligand["id"])
                if any(source_ligand[key] != ligand[key] for key in ("site_index", "element", "fractional", "position")):
                    raise ValueError("Saved coordination ligand differs from its source atom image.")
                if _disorder_conflict(molecule.metadata["crystal_structure"], center["id"], ligand["id"]):
                    raise ValueError("Saved coordination ligand belongs to an incompatible disorder group.")
            distance = np.linalg.norm(np.asarray(ligand["position"]) - center["position"])
            if not np.isclose(distance, ligand["distance"], atol=1e-10, rtol=0):
                raise ValueError("Saved coordination distance differs from its atom positions.")
        if center["edges"] != [[center["position"], row["position"]] for row in ligands]:
            raise ValueError("Saved coordination bonds differ from their source atom images.")
    network = record["network"]
    if len(network["nodes"]) > MAX_COORDINATION_IMAGES or len(network["edges"]) > MAX_COORDINATION_IMAGES:
        raise ValueError("Saved coordination network exceeds the supported size.")
    if molecule is not None:
        for node in network["nodes"]:
            image = _image(molecule.metadata["crystal_structure"], node["id"])
            if image["site_index"] != node["site_index"] or not np.allclose(image["fractional"], node["fractional"], atol=TOLERANCE, rtol=0):
                raise ValueError("Saved coordination network node differs from its source atom image.")
        crystal = molecule.metadata["crystal_structure"]
        primary = _image(crystal, record["settings"]["center_ids"][0])
        _, expected_anchor = _wrapped(primary["fractional"])
        if network.get("anchor") != expected_anchor.tolist():
            raise ValueError("Saved coordination network anchor differs from the selected center image.")
        for edge in network["edges"]:
            first = network["nodes"][edge["first"]]
            second = network["nodes"][edge["second"]]
            first_id = _image_id(crystal, first["site_index"], first["fractional"])
            fraction = np.asarray(second["fractional"]) + edge["cell_shift"]
            second_id = _image_id(crystal, second["site_index"], fraction)
            if _disorder_conflict(crystal, first_id, second_id):
                raise ValueError("Saved coordination network contains incompatible disorder groups.")
    edges = [(edge["first"], edge["second"], edge["cell_shift"]) for edge in network["edges"]]
    expected = periodic_graph_components(len(network["nodes"]), edges)
    if network["components"] != expected:
        raise ValueError("Saved coordination periodicity differs from its source edges.")
    display = np.asarray(network["display_edges"], dtype=float).reshape(-1, 2, 3)
    if not np.isfinite(display).all() or len(display) > MAX_COORDINATION_IMAGES:
        raise ValueError("Invalid saved coordination network display.")
    segments = []
    radius = record["settings"]["expansion_cells"]
    anchor = network.get("anchor")
    if not isinstance(anchor, list) or len(anchor) != 3 or any(type(value) is not int for value in anchor):
        raise ValueError("Saved coordination network anchor must be an integer cell translation.")
    for cell_shift in product(range(-radius, radius + 1), repeat=3):
        for edge in network["edges"]:
            first = np.asarray(network["nodes"][edge["first"]]["fractional"]) + cell_shift + anchor
            second = np.asarray(network["nodes"][edge["second"]]["fractional"]) + cell_shift + anchor + edge["cell_shift"]
            segments.append([(first @ cell).tolist(), (second @ cell).tolist()])
    if network["display_edges"] != segments:
        raise ValueError("Saved coordination network display differs from its periodic source edges.")
    return deepcopy(record)
