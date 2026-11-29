"""Versioned external molecular-pair energies and their crystal registration."""

from copy import deepcopy
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import uuid

import numpy as np
from scipy.spatial import cKDTree

from molecule_editor.core.parser_progress import check_parser_cancelled, report_parser_progress
from molecule_editor.crystal.external_field import field_structure_identity


ENERGY_FORMAT = "molevia-energy-framework"
ENERGY_SCHEMA_VERSION = 1
ENERGY_METADATA_KEY = "crystal_energy_frameworks"
MAX_ENERGY_PAIRS = 100_000
MAX_ENERGY_FILE_BYTES = 64 * 1024 * 1024
ENERGY_UNIT_FACTORS = {"kJ/mol": 1.0, "kcal/mol": 4.184, "hartree": 2625.4996394799, "eV": 96.4853321233}
DEFAULT_ENERGY_SETTINGS = {"component": "total", "threshold": 0.0, "radius_scale": .02,
                           "opacity": .65, "visible": True, "selected_pair": None}


def _copy(value):
    return json.loads(json.dumps(value, allow_nan=False))


def _diagnostic(code, message, pair_id=None):
    result = {"code": code, "message": message}
    if pair_id is not None:
        result["pair_id"] = pair_id
    return result


def _target_issues(target, molecule):
    identity = field_structure_identity(molecule)
    return [_diagnostic("energy_target_mismatch", f"Energy target {key} does not match the current CIF.")
            for key in ("source_sha256", "data_block", "structure_sha256")
            if target.get(key) and target[key] != identity.get(key)]


def _identity(value, crystal):
    try:
        parts = json.loads(value) if isinstance(value, str) else value
    except (ValueError, TypeError) as exc:
        raise ValueError("Invalid energy endpoint atom-image ID.") from exc
    if (not isinstance(parts, list) or len(parts) != 5
            or parts[:2] != [crystal.metadata.get("cif_source_sha256"), crystal.metadata.get("data_block")]
            or type(parts[2]) is not int or not 0 <= parts[2] < len(crystal.sites_asym)
            or type(parts[3]) is not int or not 0 <= parts[3] < len(crystal.symmetry_ops)
            or not isinstance(parts[4], list) or len(parts[4]) != 3
            or any(type(number) is not int for number in parts[4])):
        raise ValueError("Energy endpoint atom-image ID does not identify a current CIF site.")
    return parts


def _endpoint(values, crystal, options=None):
    if not isinstance(values, list) or not values or len(values) > 100_000:
        raise ValueError("Energy endpoint must contain an explicit nonempty atom-image list.")
    canonical, positions, atoms = [], [], []
    seen = set()
    for index, value in enumerate(values):
        if index % 256 == 0:
            check_parser_cancelled(options, phase="energy_endpoint")
        identity = _identity(value, crystal)
        site, operation, shift = identity[2:]
        fraction = crystal.symmetry_ops[operation].apply(crystal.sites_asym[site].frac) + shift
        if not np.isfinite(fraction).all():
            raise ValueError("Energy endpoint contains nonfinite coordinates.")
        physical = (site, *np.round(fraction, 9))
        if physical in seen:
            raise ValueError("Energy endpoint repeats a physical atom image.")
        seen.add(physical)
        canonical.append(json.dumps(identity, ensure_ascii=False, separators=(",", ":")))
        positions.append(fraction.tolist())
        atoms.append({"site_index": site, "element": crystal.sites_asym[site].element})
    xyz = np.asarray(positions) @ crystal.cell.frac_to_cart
    return {"atom_ids": canonical, "fractional": positions, "atoms": atoms, "centroid": xyz.mean(axis=0).tolist()}


def _pair_key(first, second, crystal, options=None):
    """Canonicalize an undirected pair under source symmetry and translation."""
    candidates = []
    for operation in crystal.symmetry_ops:
        check_parser_cancelled(options, phase="energy_pair_symmetry")
        endpoints = []
        for endpoint in (first, second):
            points = operation.apply(np.asarray(endpoint["fractional"]))
            endpoints.append([(atom["element"], point) for atom, point in zip(endpoint["atoms"], points, strict=True)])
        for a, b in (endpoints, endpoints[::-1]):
            offset = np.floor(np.mean([point for _, point in a], axis=0) + 1e-9)
            rows = []
            for endpoint in (a, b):
                rows.append(tuple(sorted((element, *np.rint((point - offset) * 1e8).astype(np.int64).tolist())
                                         for element, point in endpoint)))
            candidates.append(tuple(rows))
    return json.dumps(min(candidates), separators=(",", ":"))


def _shared_physical_nucleus(first, second, matrix):
    """Identify the same source nucleus through equivalent symmetry operations."""
    first_positions, second_positions = {}, {}
    for endpoint, positions in ((first, first_positions), (second, second_positions)):
        for atom, fractional in zip(endpoint["atoms"], endpoint["fractional"], strict=True):
            positions.setdefault(atom["site_index"], []).append(np.asarray(fractional) @ matrix)
    for site in first_positions.keys() & second_positions.keys():
        tree = cKDTree(first_positions[site])
        distances, _ = tree.query(second_positions[site], distance_upper_bound=1e-8)
        if np.isfinite(distances).any():
            return True
    return False


def _settings(settings, components):
    result = {**DEFAULT_ENERGY_SETTINGS, **(settings or {})}
    if result["component"] not in components:
        if settings and "component" in settings:
            raise ValueError("The selected energy component is unavailable.")
        result["component"] = components[0]
    for name in ("threshold", "radius_scale", "opacity"):
        if type(result[name]) not in (int, float) or not isfinite(result[name]):
            raise ValueError("Energy display settings must be finite numbers.")
    if result["threshold"] < 0 or result["radius_scale"] <= 0 or not 0 <= result["opacity"] <= 1:
        raise ValueError("Energy threshold, radius scale, or opacity is outside its supported range.")
    if (type(result["visible"]) is not bool
            or result["selected_pair"] is not None and not isinstance(result["selected_pair"], str)):
        raise ValueError("Invalid energy visibility or pair selection.")
    return _copy(result)


def _validate_payload(payload):
    if (not isinstance(payload, dict) or payload.get("format") != ENERGY_FORMAT
            or type(payload.get("schema_version")) is not int or payload["schema_version"] != ENERGY_SCHEMA_VERSION):
        raise ValueError("Unsupported energy framework format.")
    target = payload.get("target")
    if (not isinstance(target, dict) or not isinstance(target.get("source_sha256"), str)
            or len(target["source_sha256"]) != 64
            or any(char not in "0123456789abcdef" for char in target["source_sha256"])
            or not isinstance(target.get("data_block"), str)):
        raise ValueError("Energy framework requires the target CIF hash and data block.")
    for key in ("model", "software", "software_version"):
        if not isinstance(payload.get(key), str) or not payload[key].strip():
            raise ValueError(f"Energy framework requires {key}.")
    if not isinstance(payload.get("provenance"), dict):
        raise ValueError("Energy provenance must be a JSON object.")
    if payload.get("energy_unit") not in ENERGY_UNIT_FACTORS:
        raise ValueError("Unsupported energy unit.")
    if payload.get("sign_convention") not in {"negative_attractive", "positive_attractive"}:
        raise ValueError("Declare the energy sign convention.")
    components = payload.get("components")
    if (not isinstance(components, list) or not components or len(set(components)) != len(components)
            or any(not isinstance(value, str) or not value for value in components)):
        raise ValueError("Energy components must be unique names.")
    pairs = payload.get("pairs")
    if not isinstance(pairs, list) or len(pairs) > MAX_ENERGY_PAIRS:
        raise ValueError("Energy pair list exceeds the supported size.")
    for row in pairs:
        if not isinstance(row, dict) or not isinstance(row.get("energies"), dict):
            raise ValueError("Energy pairs require a component-value object.")
        if set(row["energies"]) - set(components):
            raise ValueError("Energy pair contains undeclared components.")
        if any(value is not None and (type(value) not in (int, float) or not isfinite(value))
               for value in row["energies"].values()):
            raise ValueError("Energy values must be finite numbers or null.")
    return components


def build_energy_framework(payload, molecule, source=None, settings=None, *, options=None):
    """Resolve explicit external molecular images and canonicalize their energies."""
    payload = _copy(payload)
    components = _validate_payload(payload)
    crystal = molecule.metadata.get("crystal_structure")
    if crystal is None:
        raise ValueError("A source CIF crystal is required for an energy framework.")
    factor = ENERGY_UNIT_FACTORS[payload["energy_unit"]]
    if payload["sign_convention"] == "positive_attractive":
        factor *= -1
    issues = _target_issues(payload["target"], molecule)
    invalid_target = bool(issues)
    pairs, keys, identifiers = [], {}, set()
    for index, row in enumerate(payload["pairs"]):
        check_parser_cancelled(options, phase="energy_pairs")
        if not isinstance(row, dict):
            raise ValueError("Energy pair must be a JSON object.")
        identifier = str(row.get("id", index + 1))
        if not identifier or identifier in identifiers:
            raise ValueError("Energy pair identifiers must be unique.")
        identifiers.add(identifier)
        energies = row.get("energies") or {}
        if not isinstance(energies, dict) or set(energies) - set(components):
            raise ValueError("Energy pair contains undeclared components.")
        values = {}
        for component in components:
            value = energies.get(component)
            if value is not None and (type(value) not in (int, float) or not isfinite(value)):
                raise ValueError("Energy values must be finite numbers or null.")
            values[component] = None if value is None else float(value) * factor
        pair = {"id": identifier, "first": None, "second": None, "energies": values, "status": "unresolved",
                "duplicate_of": None, "diagnostics": []}
        try:
            if invalid_target:
                raise ValueError("Energy source targets a different crystal.")
            first = _endpoint(row.get("first"), crystal, options)
            second = _endpoint(row.get("second"), crystal, options)
            if _shared_physical_nucleus(first, second, crystal.cell.frac_to_cart):
                raise ValueError("The endpoints share an atom image.")
            if np.linalg.norm(np.asarray(first["centroid"]) - second["centroid"]) <= 1e-9:
                raise ValueError("Energy endpoints have coincident centroids.")
            pair.update(first=first, second=second, status="resolved")
            key = _pair_key(first, second, crystal, options)
            pair["canonical_key"] = key
            if key in keys:
                original = keys[key]
                conflict = any((original["energies"][component] is None) != (values[component] is None)
                               or original["energies"][component] is not None
                               and not np.isclose(original["energies"][component], values[component], rtol=1e-9, atol=1e-8)
                               for component in components)
                pair["duplicate_of"] = original["id"]
                pair["status"] = "conflict" if conflict else "duplicate"
                if conflict:
                    original["status"] = "conflict"
                    reason = "Symmetry-equivalent energy pairs contain conflicting values."
                    pair["diagnostics"].append(reason)
                    original["diagnostics"].append(reason)
            else:
                keys[key] = pair
        except (TypeError, ValueError, IndexError) as exc:
            pair["diagnostics"].append(str(exc))
        for message in pair["diagnostics"]:
            issues.append(_diagnostic("energy_pair_unresolved", message, identifier))
        pairs.append(pair)
        report_parser_progress(options, "energy_pairs", current=index + 1, total=len(payload["pairs"]), parser="energy_framework")
    result = {"schema_version": 1, "kind": "energy_framework", "id": str(uuid.uuid4()), "name": str(payload.get("name") or "Energy framework"),
              "source": _copy(source or {"path": "", "sha256": sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
                                         "format": ENERGY_FORMAT}),
              "target": field_structure_identity(molecule), "declared_target": payload["target"],
              "model": payload["model"], "software": payload["software"], "software_version": payload["software_version"],
              "provenance": payload["provenance"], "energy_unit": "kJ/mol", "source_energy_unit": payload["energy_unit"],
              "sign_convention": "negative_attractive", "source_sign_convention": payload["sign_convention"],
              "components": components, "pairs": pairs, "settings": _settings(settings, components),
              "source_payload": payload, "issues": issues}
    return validate_energy_framework(result)


def read_energy_framework(path, molecule, settings=None, *, options=None):
    path = Path(path)
    if path.stat().st_size > MAX_ENERGY_FILE_BYTES:
        raise ValueError("Energy file exceeds the supported size.")
    check_parser_cancelled(options, phase="energy_read")
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    payload = json.loads(raw)
    result = build_energy_framework(payload, molecule, {
        "path": str(path.resolve()), "sha256": digest, "format": ENERGY_FORMAT,
    }, settings, options=options)
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Energy file changed while reading.")
    return result


def energy_pair_display(pair, record, settings=None):
    """Return explicit display state and the linear energy-to-radius mapping."""
    display = _settings({**record["settings"], **(settings or {})}, record["components"])
    value = pair["energies"][display["component"]]
    state = pair["status"]
    if state == "resolved":
        if value is None:
            state = "missing"
        elif value == 0:
            state = "zero"
        elif not display["visible"]:
            state = "hidden"
        elif abs(value) < display["threshold"]:
            state = "below_threshold"
        else:
            state = "visible"
    color = [0.15, .32, .86] if value is not None and value < 0 else [.88, .18, .13]
    return {"state": state, "value": value, "radius": abs(value or 0) * display["radius_scale"],
            "color": color, "opacity": display["opacity"], "component": display["component"]}


def energy_framework_issues(record, molecule, base_path=None, *, check_source=True):
    issues = deepcopy(record.get("issues") or [])
    issues.extend(_target_issues(record["target"], molecule))
    issues.extend(_target_issues(record["declared_target"], molecule))
    source = record["source"]
    path = Path(source.get("path") or "")
    if check_source and source.get("path"):
        if not path.is_absolute() and base_path is not None:
            path = Path(base_path) / path
        try:
            digest = sha256(path.read_bytes()).hexdigest()
        except OSError:
            digest = None
        if digest is None:
            issues.append(_diagnostic("energy_source_unavailable", "The energy source is unavailable. Embedded values are retained."))
        elif digest != source.get("sha256"):
            issues.append(_diagnostic("energy_source_changed", "The energy source has changed since it was imported."))
    return issues


def validate_energy_framework(record, molecule=None):
    """Validate a persisted resolved record without changing its numeric values."""
    if not isinstance(record, dict) or type(record.get("schema_version")) is not int or record["schema_version"] != 1:
        raise ValueError("Unsupported saved energy framework.")
    components = _validate_payload(record.get("source_payload"))
    if record.get("components") != components or record.get("energy_unit") != "kJ/mol" or record.get("sign_convention") != "negative_attractive":
        raise ValueError("Saved energy component or unit contract is invalid.")
    if (record.get("kind") != "energy_framework" or not isinstance(record.get("id"), str)
            or not isinstance(record.get("name"), str)):
        raise ValueError("Saved energy identity is invalid.")
    source = record.get("source") or {}
    if (not isinstance(source.get("path"), str) or not isinstance(source.get("sha256"), str)
            or len(source["sha256"]) != 64):
        raise ValueError("Saved energy source identity is invalid.")
    _settings(record.get("settings"), components)
    pairs = record.get("pairs")
    if not isinstance(pairs, list) or len(pairs) != len(record["source_payload"]["pairs"]):
        raise ValueError("Saved energy pair count is invalid.")
    identifiers = set()
    payload = record["source_payload"]
    for name in ("model", "software", "software_version", "provenance"):
        if record.get(name) != payload.get(name):
            raise ValueError("Saved energy provenance differs from the source payload.")
    if record.get("declared_target") != payload["target"]:
        raise ValueError("Saved energy declared target differs from its source payload.")
    factor = ENERGY_UNIT_FACTORS[payload["energy_unit"]]
    factor *= -1 if payload["sign_convention"] == "positive_attractive" else 1
    for pair, raw in zip(pairs, payload["pairs"], strict=True):
        identifier = pair.get("id")
        if not isinstance(identifier, str) or identifier in identifiers:
            raise ValueError("Saved energy pair IDs are invalid.")
        identifiers.add(identifier)
        if pair.get("status") not in {"resolved", "unresolved", "duplicate", "conflict"}:
            raise ValueError("Saved energy pair status is invalid.")
        if set(pair.get("energies") or {}) != set(components):
            raise ValueError("Saved energy values are incomplete.")
        if any(value is not None and (type(value) not in (int, float) or not isfinite(value))
               for value in pair["energies"].values()):
            raise ValueError("Saved energy values are invalid.")
        for component, value in pair["energies"].items():
            original = (raw.get("energies") or {}).get(component)
            if (value is None) != (original is None) or value is not None and not np.isclose(value, original * factor, rtol=1e-12, atol=1e-12):
                raise ValueError("Saved energy value differs from its source unit conversion.")
        if pair["status"] != "unresolved":
            for endpoint in (pair.get("first"), pair.get("second")):
                if not isinstance(endpoint, dict) or not endpoint.get("atom_ids"):
                    raise ValueError("Saved energy endpoint is incomplete.")
                points = np.asarray(endpoint.get("fractional"), dtype=float)
                centroid = np.asarray(endpoint.get("centroid"), dtype=float)
                if points.shape != (len(endpoint["atom_ids"]), 3) or centroid.shape != (3,) or not np.isfinite(points).all() or not np.isfinite(centroid).all():
                    raise ValueError("Saved energy endpoint coordinates are invalid.")
                if molecule is not None and not _target_issues(record["target"], molecule):
                    resolved = _endpoint(endpoint["atom_ids"], molecule.metadata["crystal_structure"])
                    if (not np.allclose(resolved["centroid"], centroid, atol=1e-8, rtol=1e-9)
                            or not np.allclose(resolved["fractional"], points, atol=1e-10, rtol=1e-10)):
                        raise ValueError("Saved energy endpoint does not match its CIF atom images.")
            if molecule is not None and not _target_issues(record["target"], molecule):
                matrix = molecule.metadata["crystal_structure"].cell.frac_to_cart
                if _shared_physical_nucleus(pair["first"], pair["second"], matrix):
                    raise ValueError("Saved energy endpoints share a physical nucleus.")
    if record["settings"]["selected_pair"] is not None and record["settings"]["selected_pair"] not in identifiers:
        raise ValueError("Saved energy pair selection is unresolved.")
    return _copy(record)
