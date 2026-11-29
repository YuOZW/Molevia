"""Portable crystal figure snapshots built from the existing molecule model.

Only explicitly supported model and presentation fields cross this boundary.
VTK/Qt objects, runtime caches, and loader handles never enter a scene file.
"""

from __future__ import annotations

from dataclasses import asdict
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Mapping

import numpy as np

from molecule_editor.core.documents import DocumentKind, annotate_document_kind, infer_document_kind
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.crystal.models import (
    CifReadWarning,
    CrystalBondRecord,
    CrystalHydrogenBondRecord,
    CrystalSite,
    CrystalStructure,
    SymmetryOperation,
    UnitCell,
)
from molecule_editor.version import APP_VERSION_LABEL

SCENE_FORMAT = "molevia-crystal-scene"
SCENE_SCHEMA_VERSION = 1
SCENE_SUFFIX = ".molevia-scene"

_MOLECULE_METADATA_KEYS = frozenset({
    "document_kind", "document_read_only_reason", "document_label", "document_source_path",
    "editable_copy", "editable_copy_of_document_kind", "editable_copy_of_source_path", "crystal_extraction_origin",
    "atom_properties", "bond_properties", "chem_annotations",
    "structure_revision", "geometry_revision", "edit_revision", "structure_settings",
    "view_center_key", "view_center_xyz", "camera_projection_mode", "atom_colors_u8",
    "crystal_view", "tree_kind", "crystal_instances", "crystal_component_ids", "crystal_component_count",
    "crystal_unit_cell", "crystal_cell_ranges", "crystal_display_mode", "crystal_display_label",
    "crystal_color_by_molecule", "crystal_packing_counts", "crystal_packing_state", "crystal_packing_preset_id",
    "crystal_fractional_bounds", "crystal_packing_inclusion", "crystal_packing_bounds_convention", "crystal_centroid_atoms",
    "crystal_selected_seed_records", "crystal_environment_radius", "crystal_interaction_grow_generations",
    "crystal_interaction_grow_radius", "crystal_shell_grow_shells", "crystal_shell_grow_radius",
    "crystal_view_axis", "crystal_view_axis_plan", "crystal_custom_contacts", "crystal_highlight_contacts",
    "crystal_last_interactions", "crystal_disorder_components", "crystal_min_occupancy_filter",
    "crystal_disorder_group_filter", "crystal_disorder_group_filters", "crystal_disorder_include_ungrouped",
    "crystal_disorder_assembly_filter", "crystal_disorder_assembly_filters", "crystal_disorder_include_unassembled",
    "crystal_major_occupancy_only", "crystal_show_hidden_disorder_parts", "crystal_selected_disorder_component",
    "crystal_disorder_assembly_choices", "crystal_disorder_display_model", "crystal_disorder_unresolved_assemblies",
    "cif_roundtrip_metadata", "crystal_figure_state", "crystal_scene_view", "crystal_figure_contact_data",
    "crystal_labels", "crystal_measurements", "crystal_annotations", "crystal_contacts",
    "crystal_visible_contact_ids", "crystal_hidden_instance_ids", "crystal_named_selections",
    "crystal_style_overrides", "crystal_hydrogen_mode", "crystal_pinned_visible_hydrogens", "crystal_pinned_hidden_hydrogens",
    "crystal_external_fields",
    "crystal_analysis_layers",
})

_CRYSTAL_METADATA_KEYS = frozenset({
    "data_block", "data_block_index", "data_block_count", "cif_source_sha256", "cif_loader",
    "formula_sum", "formula_moiety", "cell_formula_units_Z", "density", "r_factor", "wR_factor", "theta_max",
    "raw_scalars", "adp_basis", "space_group_hall", "unresolved_cif_sites", "unresolved_cif_aniso_labels",
    "symmetry_source", "symmetry_generation_source", "symmetry_generation_warning", "symmetry_setting_conflict",
    "cif_symmetry_operations", "cif_symmetry_references", "cif_symmetry_invalid_operation_ids",
    "cif_symmetry_duplicate_operation_ids", "cif_symmetry_operations_ignored_for_packing", "packing_completion_warning",
})


def _json_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if isinstance(value, np.ndarray):
        return _json_value(value.tolist())
    if isinstance(value, np.generic):
        return _json_value(value.item())
    if isinstance(value, Mapping):
        if any(not isinstance(key, str) for key in value):
            raise ValueError("Scene dictionary keys must be strings.")
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    raise ValueError(f"Unsupported scene value: {type(value).__name__}")


def _encoded(value: Any) -> bytes:
    return json.dumps(_json_value(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _metadata(source: Mapping[str, Any], keys: frozenset[str]) -> dict[str, Any]:
    if not isinstance(source, Mapping):
        raise ValueError("Scene metadata must be an object.")
    return {key: _json_value(source[key]) for key in sorted(keys & source.keys())}


def _crystal_payload(crystal: CrystalStructure) -> dict[str, Any]:
    return {
        "name": crystal.name,
        "path": crystal.path,
        "cell": crystal.cell.as_metadata(),
        "sites": [asdict(site) for site in crystal.sites_asym],
        "symmetry_operations": [asdict(op) for op in crystal.symmetry_ops],
        "space_group_name": crystal.space_group_name,
        "space_group_number": crystal.space_group_number,
        "metadata": _metadata(crystal.metadata, _CRYSTAL_METADATA_KEYS),
        "geom_bonds": [asdict(record) for record in crystal.geom_bonds],
        "geom_hbonds": [asdict(record) for record in crystal.geom_hbonds],
        "read_warnings": [asdict(warning) for warning in crystal.read_warnings],
    }


def capture_crystal_scene(mol: Molecule, *, camera: Mapping[str, Any] | None = None, export: Mapping[str, Any] | None = None) -> bytes:
    """Capture current structure and figure settings into immutable UTF-8 bytes."""
    if mol.cube is not None:
        raise ValueError("Crystal scene snapshots do not yet embed volumetric grids.")
    kind = infer_document_kind(mol) or DocumentKind.MOLECULE
    if kind not in (DocumentKind.MOLECULE, DocumentKind.CRYSTAL):
        raise ValueError("Crystal scenes support crystal and editable molecule documents.")
    crystal = mol.metadata.get("crystal_structure")
    if crystal is not None and not isinstance(crystal, CrystalStructure):
        raise ValueError("The crystal source model is invalid.")
    molecule = {
        "name": mol.name,
        "path": str(mol.metadata.get("crystal_scene_source_path", mol.path)),
        "atoms": [{"symbol": str(atom.symbol), "x": float(atom.x), "y": float(atom.y), "z": float(atom.z), "charge": float(atom.charge)} for atom in mol.atoms],
        "bonds": [{key: value for key, value in asdict(bond).items() if value is not None} for bond in mol.bonds],
        "source_format": mol.source_format,
        "comment": mol.comment,
        "read_only": mol.read_only,
        "modified": mol.modified,
        "metadata": _metadata(mol.metadata, _MOLECULE_METADATA_KEYS),
    }
    molecule["metadata"]["document_kind"] = kind.value
    layer_records = molecule["metadata"].get("crystal_analysis_layers")
    if layer_records is not None:
        from molecule_editor.crystal.analysis_layers import validate_analysis_layers

        validate_analysis_layers(layer_records, mol)
    fields = molecule["metadata"].get("crystal_external_fields")
    if fields is not None:
        from molecule_editor.crystal.external_field import validate_external_field

        if not isinstance(fields, list):
            raise ValueError("Scene external fields must be a list.")
        molecule["metadata"]["crystal_external_fields"] = [validate_external_field(record) for record in fields]
        identities = [record["id"] for record in molecule["metadata"]["crystal_external_fields"]]
        if len(set(identities)) != len(identities):
            raise ValueError("The scene contains duplicate external field IDs.")
    figure = mol.metadata.get("crystal_figure_state") or {}
    types = set(figure.get("contact_types") or ())
    if types:
        from molecule_editor.crystal.figure_state import cached_crystal_figure_contacts

        rows = cached_crystal_figure_contacts(mol, types)
        if rows is not None:
            molecule["metadata"]["crystal_figure_contact_data"] = {
                "types": sorted(types), "rows": rows,
                "unresolved": mol.metadata.get("crystal_unresolved_reported_contacts") or [],
            }
    revision = {key: molecule[key] for key in ("atoms", "bonds")}
    revision["chemistry"] = {key: molecule["metadata"][key] for key in ("atom_properties", "bond_properties", "chem_annotations") if key in molecule["metadata"]}
    payload = {
        "format": SCENE_FORMAT,
        "schema_version": SCENE_SCHEMA_VERSION,
        "application_version": APP_VERSION_LABEL,
        "structure_revision_sha256": sha256(_encoded(revision)).hexdigest(),
        "molecule": molecule,
        "crystal": None if crystal is None else _crystal_payload(crystal),
        "camera": camera if camera is not None else mol.metadata.get("crystal_scene_camera"),
        "export": export if export is not None else mol.metadata.get("crystal_scene_export"),
    }
    if fields is not None:
        payload["external_fields_sha256"] = sha256(_encoded(molecule["metadata"]["crystal_external_fields"])).hexdigest()
    if layer_records is not None:
        payload["analysis_layers_sha256"] = sha256(_encoded(layer_records)).hexdigest()
    return _encoded(payload)


def _decoded(snapshot: bytes) -> dict[str, Any]:
    def reject_constant(value: str) -> None:
        raise ValueError(f"Nonfinite number in scene: {value}")

    try:
        data = json.loads(snapshot, parse_constant=reject_constant)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("The scene is not valid UTF-8 JSON.") from exc
    if not isinstance(data, dict) or data.get("format") != SCENE_FORMAT:
        raise ValueError("This file is not a Molevia crystal scene.")
    version = data.get("schema_version")
    if type(version) is not int or version != SCENE_SCHEMA_VERSION:
        raise ValueError(f"Unsupported crystal scene schema version {version!r}; supported version is {SCENE_SCHEMA_VERSION}.")
    if not isinstance(data.get("molecule"), dict):
        raise ValueError("The scene has no molecule state.")
    return data


def write_crystal_scene(path: str | Path, snapshot: bytes) -> None:
    """Atomically write a previously captured scene without recapturing the GUI."""
    if not isinstance(snapshot, bytes):
        raise TypeError("A scene snapshot must be immutable bytes.")
    _decoded(snapshot)
    _write_scene_bytes(Path(path), snapshot)


def restore_crystal_scene_file(path: str | Path, previous: bytes | None) -> None:
    """Restore the sidecar after publication of its matching PNG fails."""
    target = Path(path)
    if previous is None:
        target.unlink(missing_ok=True)
    else:
        _write_scene_bytes(target, previous)


def _write_scene_bytes(target: Path, snapshot: bytes) -> None:
    temporary = None
    try:
        with NamedTemporaryFile(mode="wb", dir=target.parent, prefix=f".{target.name}.", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(snapshot)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _array(value: Any, shape: tuple[int, ...], name: str) -> np.ndarray:
    array = np.asarray(value, dtype=np.float64)
    if array.shape != shape or not np.isfinite(array).all():
        raise ValueError(f"Invalid scene {name}.")
    return array


def _restore_crystal(data: Mapping[str, Any]) -> CrystalStructure:
    parameters = data["cell"]
    values = _array([parameters[name] for name in ("a", "b", "c", "alpha", "beta", "gamma")], (6,), "cell parameters")
    if np.any(values[:3] <= 0) or np.any(values[3:] <= 0) or np.any(values[3:] >= 180):
        raise ValueError("Invalid scene cell lengths or angles.")
    cell = UnitCell.from_parameters(*values)
    matrix = _array(parameters["frac_to_cart"], (3, 3), "cell basis")
    if not np.allclose(cell.frac_to_cart, matrix, atol=1e-10, rtol=1e-10):
        raise ValueError("The saved cell parameters and basis disagree.")
    sites = []
    for record in data["sites"]:
        site = {key: record[key] for key in CrystalSite.__dataclass_fields__ if key in record}
        site["frac"] = _array(site["frac"], (3,), "site coordinates")
        if site.get("uij") is not None:
            site["uij"] = _array(site["uij"], (3, 3), "ADP tensor")
        sites.append(CrystalSite(**site))
    operations = []
    for record in data["symmetry_operations"]:
        operations.append(SymmetryOperation(
            int(record["op_id"]), _array(record["rotation"], (3, 3), "symmetry rotation"),
            _array(record["translation"], (3,), "symmetry translation"), str(record["text"]),
        ))
    if not operations:
        raise ValueError("The saved crystal has no symmetry operations.")
    return CrystalStructure(
        name=str(data["name"]), path=str(data["path"]), cell=cell, sites_asym=sites, symmetry_ops=operations,
        space_group_name=data.get("space_group_name"), space_group_number=data.get("space_group_number"),
        metadata=_metadata(data.get("metadata", {}), _CRYSTAL_METADATA_KEYS),
        geom_bonds=[CrystalBondRecord(**record) for record in data.get("geom_bonds", [])],
        geom_hbonds=[CrystalHydrogenBondRecord(**record) for record in data.get("geom_hbonds", [])],
        read_warnings=[CifReadWarning(**record) for record in data.get("read_warnings", [])],
    )


def _source_issues(source_path: str, expected_hash: str | None, scene_path: Path) -> list[dict[str, Any]]:
    if not source_path:
        return []
    source = Path(source_path)
    if not source.is_absolute():
        source = scene_path.parent / source
    try:
        with source.open("rb") as stream:
            actual_hash = file_digest(stream, "sha256").hexdigest()
    except OSError:
        return [{"code": "source_unavailable", "message": "元のCIFを参照できません。保存された構造を表示します。", "path": str(source)}]
    if expected_hash and actual_hash != expected_hash:
        return [{"code": "source_changed", "message": "元のCIFが保存時から変更されています。保存された構造を表示します。", "path": str(source)}]
    if not expected_hash:
        return [{"code": "source_hash_unavailable", "message": "元のCIFの保存時ハッシュを確認できません。", "path": str(source)}]
    return []


def _instance_issues(mol: Molecule, crystal: CrystalStructure) -> list[dict[str, Any]]:
    records = mol.metadata.get("crystal_instances")
    if records is None:
        return []
    if not isinstance(records, list) or len(records) != len(mol.atoms):
        return [{"code": "instance_count_mismatch", "message": "表示像の参照数と保存された原子数が一致しません。"}]
    issues = []
    identity_prefix = [crystal.metadata.get("cif_source_sha256"), crystal.metadata.get("data_block")]
    for index, record in enumerate(records):
        try:
            site_index, op_index = record["site_index"], record["symop_index"]
            if type(site_index) is not int or type(op_index) is not int or not 0 <= site_index < len(crystal.sites_asym) or not 0 <= op_index < len(crystal.symmetry_ops):
                raise ValueError("unknown source site or operation")
            site = crystal.sites_asym[site_index]
            shift = record["cell_shift"]
            if not isinstance(shift, list) or len(shift) != 3 or any(type(value) is not int for value in shift):
                raise ValueError("invalid cell shift")
            if record.get("label") != site.label or mol.atoms[index].symbol != site.element:
                raise ValueError("source identity differs")
            frac = crystal.symmetry_ops[op_index].apply(site.frac) + shift
            if not np.allclose(crystal.cell.frac_to_cartesian(frac), mol.atoms[index].pos(), atol=1e-6, rtol=0):
                raise ValueError("display coordinates do not match the source image")
            identity = _encoded([*identity_prefix, site_index, op_index, shift]).decode("utf-8")
            saved_identity = record.get("scene_instance_id")
            if saved_identity is not None and saved_identity != identity:
                raise ValueError("saved identity differs")
            record["scene_instance_id"] = identity
        except (KeyError, TypeError, ValueError):
            issues.append({"code": "unresolved_instance", "message": "表示像の元siteまたは対称操作を解決できません。", "atom_index": index})
    return issues


def _figure_reference_issues(mol: Molecule) -> list[dict]:
    state = mol.metadata.get("crystal_figure_state")
    if not isinstance(state, dict):
        return []
    records = mol.metadata.get("crystal_instances") or []
    identities = {record.get("scene_instance_id") for record in records if isinstance(record, dict)}
    requested = set()
    for key in ("hidden_instances", "isolated_instances", "label_instances", "selected_hydrogens", "keep_hydrogens", "hide_hydrogens"):
        if isinstance(state.get(key), list):
            requested.update(value for value in state[key] if isinstance(value, str))
    for key in ("styles", "colors", "sizes", "opacities", "label_offsets", "label_texts"):
        if isinstance(state.get(key), dict):
            requested.update(state[key])
    for item in state.get("measurements") or ():
        if isinstance(item, dict) and isinstance(item.get("instances"), list):
            requested.update(value for value in item["instances"] if isinstance(value, str))
    for annotation in state.get("geometry_annotations") or ():
        if not isinstance(annotation, dict):
            continue
        for group in annotation.get("groups") or ():
            if isinstance(group, dict):
                requested.update(value for value in group.get("instances") or () if isinstance(value, str))
    groups = state.get("named_selections")
    if isinstance(groups, dict):
        for group in groups.values():
            if isinstance(group, dict) and isinstance(group.get("instances"), list):
                requested.update(value for value in group["instances"] if isinstance(value, str))
    missing = sorted(requested - identities)
    if not missing:
        return []
    return [{"code": "unresolved_figure_references", "message": f"現在の表示範囲にない図の原子参照が {len(missing)} 件あります。", "instance_ids": missing}]


def _restore_figure_contacts(mol: Molecule, issues: list[dict]) -> None:
    saved = mol.metadata.pop("crystal_figure_contact_data", None)
    if not isinstance(saved, dict):
        return
    from molecule_editor.crystal.figure_state import _contact_indices, cache_crystal_figure_contacts

    figure = mol.metadata.get("crystal_figure_state") or {}
    types = set(figure.get("contact_types") or ())
    rows = saved.get("rows")
    if not isinstance(rows, list) or sorted(types) != saved.get("types"):
        return
    invalid_indices = {issue.get("atom_index") for issue in issues if issue.get("code") == "unresolved_instance"}
    resolved = []
    for row in rows:
        try:
            indices = _contact_indices(row) if isinstance(row, dict) else ()
        except (TypeError, ValueError):
            indices = ()
        if indices and all(0 <= i < len(mol.atoms) and i not in invalid_indices for i in indices):
            resolved.append(row)
    if len(resolved) != len(rows):
        issues.append({"code": "unresolved_figure_contacts", "message": "原子の表示像を解決できない接触があります。"})
    cache_crystal_figure_contacts(mol, types, resolved)
    if isinstance(saved.get("unresolved"), list):
        mol.metadata["crystal_unresolved_reported_contacts"] = saved["unresolved"]


def _restore_external_fields(mol: Molecule, data: Mapping[str, Any], scene_path: Path, issues: list[dict]) -> None:
    fields = mol.metadata.get("crystal_external_fields")
    if fields is None:
        if "external_fields_sha256" in data:
            raise ValueError("The scene external field data are missing.")
        return
    if not isinstance(fields, list):
        raise ValueError("Scene external fields must be a list.")
    expected_hash = data.get("external_fields_sha256")
    if expected_hash != sha256(_encoded(fields)).hexdigest():
        raise ValueError("The saved external field hash does not match its embedded data.")
    from molecule_editor.crystal.external_field import external_field_issues, validate_external_field

    restored = []
    identities = set()
    for record in fields:
        layer = validate_external_field(record)
        if "hirshfeld" in layer:
            from molecule_editor.crystal.hirshfeld import validate_hirshfeld

            validate_hirshfeld(layer["hirshfeld"], layer["surface"], molecule=mol)
        identity = layer["id"]
        if identity in identities:
            raise ValueError("The scene contains duplicate external field IDs.")
        identities.add(identity)
        restored.append(layer)
        for issue in external_field_issues(layer, mol, base_path=scene_path.parent):
            issues.append({**issue, "layer_id": identity, "layer_name": layer.get("name", "")})
    mol.metadata["crystal_external_fields"] = restored


def _restore_analysis_layers(mol, data, scene_path, issues):
    layers = mol.metadata.get("crystal_analysis_layers")
    if layers is None and "analysis_layers_sha256" not in data:
        return
    if layers is None or data.get("analysis_layers_sha256") != sha256(_encoded(layers)).hexdigest():
        raise ValueError("The saved crystallographic analysis hash does not match its embedded data.")
    from molecule_editor.crystal.analysis_layers import analysis_source_issues, validate_analysis_layers

    validate_analysis_layers(layers, mol)
    issues.extend(analysis_source_issues(layers, mol, scene_path.parent))


def read_crystal_scene(path: str | Path) -> Molecule:
    """Restore embedded structure and presentation without re-inferring bonds."""
    scene_path = Path(path)
    return decode_crystal_scene(scene_path.read_bytes(), scene_path)


def decode_crystal_scene(snapshot: bytes, scene_path: str | Path) -> Molecule:
    """Restore a scene from either a standalone file or a comparison panel."""
    scene_path = Path(scene_path)
    data = _decoded(snapshot)
    source = data["molecule"]
    try:
        atoms = []
        for record in source["atoms"]:
            coordinates = _array([record["x"], record["y"], record["z"], record.get("charge", 0.0)], (4,), "atom coordinates/charge")
            atoms.append(Atom(str(record["symbol"]), *coordinates))
        bonds = []
        for record in source["bonds"]:
            i, j, order = record["i"], record["j"], record["order"]
            if any(type(value) is not int for value in (i, j, order)) or not (0 <= i < len(atoms) and 0 <= j < len(atoms)) or i == j or order not in (1, 2, 3, 4):
                raise ValueError("Invalid scene bond.")
            provenance = record.get("provenance")
            if provenance not in (None, "cif_reported", "inferred", "user_override"):
                raise ValueError("Unsupported scene bond provenance.")
            bonds.append(Bond(i, j, order, provenance=provenance))
        metadata = _metadata(source.get("metadata", {}), _MOLECULE_METADATA_KEYS)
        kind = metadata.get("document_kind", "molecule")
        if kind not in {"molecule", "crystal"}:
            raise ValueError("Unsupported scene document kind.")
        mol = Molecule(
            name=str(source["name"]), path=str(scene_path), atoms=atoms, bonds=bonds,
            source_format=str(source.get("source_format", "xyz")), comment=str(source.get("comment", "")),
            read_only=bool(source.get("read_only", False)), modified=bool(source.get("modified", False)), metadata=metadata,
        )
        revision = {"atoms": source["atoms"], "bonds": source["bonds"], "chemistry": {key: metadata[key] for key in ("atom_properties", "bond_properties", "chem_annotations") if key in metadata}}
        if sha256(_encoded(revision)).hexdigest() != data.get("structure_revision_sha256"):
            raise ValueError("The saved structure revision hash does not match its atom/bond state.")
        issues = []
        unknown_keys = sorted(data.keys() - {"format", "schema_version", "application_version", "structure_revision_sha256", "external_fields_sha256", "molecule", "crystal", "camera", "export"})
        if unknown_keys:
            issues.append({"code": "unknown_scene_fields", "message": "この版が扱わないシーン項目があります。", "fields": unknown_keys})
        if data.get("crystal") is not None:
            crystal = _restore_crystal(data["crystal"])
            metadata["crystal_structure"] = crystal
            metadata["crystal_summary"] = crystal.summary_dict()
            issues.extend(_source_issues(crystal.path, crystal.metadata.get("cif_source_sha256"), scene_path))
            issues.extend(_instance_issues(mol, crystal))
            issues.extend(_figure_reference_issues(mol))
        elif kind == "crystal":
            raise ValueError("The scene has no embedded crystal source.")
        elif isinstance(metadata.get("crystal_extraction_origin"), dict):
            origin = metadata["crystal_extraction_origin"]
            issues.extend(_source_issues(str(origin.get("path", "")), origin.get("source_sha256"), scene_path))
        for key in ("camera", "export"):
            if data.get(key) is not None and not isinstance(data[key], dict):
                raise ValueError(f"Invalid scene {key} settings.")
            metadata[f"crystal_scene_{key}"] = data.get(key)
        metadata["crystal_scene_path"] = str(scene_path)
        metadata["crystal_scene_source_path"] = str(source.get("path", ""))
        metadata["crystal_scene_revision_sha256"] = data["structure_revision_sha256"]
        metadata["crystal_scene_issues"] = issues
        _restore_figure_contacts(mol, issues)
        _restore_external_fields(mol, data, scene_path, issues)
        _restore_analysis_layers(mol, data, scene_path, issues)
        annotate_document_kind(mol, kind)
        return mol
    except (KeyError, TypeError, OverflowError, np.linalg.LinAlgError) as exc:
        raise ValueError("The crystal scene contains invalid or incomplete structure data.") from exc
