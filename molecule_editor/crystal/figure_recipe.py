"""Portable, versioned crystal figure recipes and retryable batch records."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, field
from hashlib import sha256
import json
from pathlib import Path
from typing import Callable

from molecule_editor.core.models import Molecule
from molecule_editor.crystal.figure_state import display_instance_ids
from molecule_editor.crystal.scene_storage import _write_scene_bytes


RECIPE_FORMAT = "molevia-crystal-figure-recipe"
RECIPE_VERSION = 1
RECIPE_SUFFIX = ".molevia-recipe"


@dataclass(frozen=True)
class RecipeReferenceResult:
    source_id: str
    status: str
    target_id: str | None = None
    candidates: tuple[str, ...] = ()


@dataclass(frozen=True)
class RecipeApplication:
    ok: bool
    state: dict
    camera: dict | None
    view: dict
    export: dict
    references: tuple[RecipeReferenceResult, ...] = ()
    notes: tuple[str, ...] = ()
    extensions: dict = field(default_factory=dict)


def _json_copy(value):
    return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))


def _instance_descriptors(mol: Molecule) -> dict[str, dict]:
    records = mol.metadata.get("crystal_instances") or []
    crystal = mol.metadata.get("crystal_structure")
    operations = getattr(crystal, "symmetry_ops", ())
    descriptors = {}
    for index, ident in enumerate(display_instance_ids(mol)):
        if ident is None:
            continue
        record = records[index]
        op = record["symop_index"]
        operation = operations[op] if 0 <= op < len(operations) else None
        descriptors[ident] = {
            "label": record.get("label"), "element": mol.atoms[index].symbol,
            "operation": None if operation is None else {
                "rotation": operation.rotation.tolist(), "translation": operation.translation.tolist(),
            },
            "shift": list(record["cell_shift"]),
        }
    return descriptors


def _collect_reference_ids(value, known: set[str]) -> set[str]:
    if isinstance(value, str):
        if value in known:
            return {value}
        if value.startswith("["):
            try:
                parts = json.loads(value)
                if isinstance(parts, list) and len(parts) == 5 and type(parts[2]) is int and type(parts[3]) is int and isinstance(parts[4], list) and len(parts[4]) == 3:
                    return {value}
            except ValueError:
                pass
        return set()
    if isinstance(value, list):
        return set().union(*(_collect_reference_ids(item, known) for item in value)) if value else set()
    if isinstance(value, dict):
        return _collect_reference_ids(list(value), known) | _collect_reference_ids(list(value.values()), known)
    return set()


def capture_figure_recipe(mol: Molecule, *, camera: dict | None = None, view: dict | None = None,
                          export: dict | None = None, extensions: dict | None = None) -> dict:
    """Capture presentation and its reference contract, excluding source coordinates."""
    state = _json_copy(mol.metadata.get("crystal_figure_state") or {})
    for assignment in state.get("component_roles") or ():
        if assignment.get("scope") == "chemical_component":
            assignment["instances"] = []
    descriptors = _instance_descriptors(mol)
    used = _collect_reference_ids(state, set(descriptors))
    crystal = mol.metadata.get("crystal_structure")
    metadata = getattr(crystal, "metadata", {})
    return _json_copy({
        "format": RECIPE_FORMAT, "schema_version": RECIPE_VERSION,
        "source": {"sha256": metadata.get("cif_source_sha256"), "block": metadata.get("data_block")},
        "state": state, "references": {ident: descriptors.get(ident, {"unresolved": True}) for ident in sorted(used)},
        "camera": camera, "view": view or {}, "export": export or {}, "extensions": extensions or {},
    })


def validate_figure_recipe(recipe: dict) -> dict:
    if not isinstance(recipe, dict) or recipe.get("format") != RECIPE_FORMAT:
        raise ValueError("This file is not a Molevia crystal figure recipe.")
    version = recipe.get("schema_version")
    if type(version) is not int or version != RECIPE_VERSION:
        raise ValueError(f"Unsupported crystal recipe schema version {version!r}.")
    for key in ("source", "state", "references", "view", "export", "extensions"):
        if not isinstance(recipe.get(key), dict):
            raise ValueError(f"The crystal recipe has invalid {key} data.")
    if recipe.get("camera") is not None and not isinstance(recipe["camera"], dict):
        raise ValueError("The crystal recipe has invalid camera data.")
    return _json_copy(recipe)


def write_figure_recipe(path: str | Path, recipe: dict) -> None:
    checked = validate_figure_recipe(recipe)
    _write_scene_bytes(Path(path), json.dumps(checked, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8"))


def read_figure_recipe(path: str | Path) -> dict:
    def reject_constant(value):
        raise ValueError(f"Nonfinite recipe value {value}.")

    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"), parse_constant=reject_constant)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("The crystal recipe is not valid UTF-8 JSON.") from exc
    return validate_figure_recipe(raw)


def _descriptor_key(descriptor: dict) -> str:
    return json.dumps(descriptor, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _remap(value, correspondence: dict[str, str]):
    if isinstance(value, str):
        return correspondence.get(value, value)
    if isinstance(value, list):
        return [_remap(item, correspondence) for item in value]
    if isinstance(value, dict):
        return {correspondence.get(key, key): _remap(item, correspondence) for key, item in value.items()}
    return value


def apply_figure_recipe(mol: Molecule, recipe: dict, *, explicit_mapping: dict[str, str] | None = None) -> RecipeApplication:
    """Resolve every referenced atom before returning a state that can be committed."""
    checked = validate_figure_recipe(recipe)
    targets = _instance_descriptors(mol)
    by_descriptor: dict[str, list[str]] = {}
    for ident, descriptor in targets.items():
        by_descriptor.setdefault(_descriptor_key(descriptor), []).append(ident)
    explicit = explicit_mapping or {}
    crystal = mol.metadata.get("crystal_structure")
    metadata = getattr(crystal, "metadata", {})
    source = checked["source"]
    same_source = bool(source.get("sha256")) and source.get("sha256") == metadata.get("cif_source_sha256") and source.get("block") == metadata.get("data_block")
    mapping, evidence, used = {}, [], set()
    for ident, descriptor in checked["references"].items():
        if not isinstance(descriptor, dict):
            raise ValueError("The crystal recipe contains an invalid atom reference.")
        chosen = explicit.get(ident)
        if chosen is not None:
            if chosen not in targets or targets[chosen].get("element") != descriptor.get("element"):
                evidence.append(RecipeReferenceResult(ident, "invalid_manual_mapping"))
                continue
            candidates = [chosen]
        elif same_source and ident in targets and _descriptor_key(targets[ident]) == _descriptor_key(descriptor):
            candidates = [ident]
        else:
            candidates = by_descriptor.get(_descriptor_key(descriptor), [])
        if len(candidates) != 1:
            evidence.append(RecipeReferenceResult(ident, "missing" if not candidates else "ambiguous", candidates=tuple(candidates)))
            continue
        target = candidates[0]
        if target in used:
            evidence.append(RecipeReferenceResult(ident, "mapping_collision", candidates=(target,)))
            continue
        used.add(target)
        mapping[ident] = target
        evidence.append(RecipeReferenceResult(ident, "manual" if chosen else "resolved", target))
    ok = len(mapping) == len(checked["references"])
    notes = []
    state = _remap(checked["state"], mapping) if ok else {}
    if ok and state.get("contact_ids") and not same_source:
        ok = False
        notes.append("Selected contact IDs belong to another source. Select the corresponding target contacts before reapplying this recipe.")
    if ok and state.get("measurements"):
        from molecule_editor.crystal.figure_state import build_crystal_measurement

        indices = {ident: index for index, ident in enumerate(display_instance_ids(mol)) if ident}
        measurements = []
        for item in state["measurements"]:
            refs = item.get("instances") if isinstance(item, dict) else None
            if not isinstance(refs, list) or any(ident not in indices for ident in refs):
                ok = False
                notes.append("A measurement could not be resolved against the target.")
                break
            measurements.append(build_crystal_measurement(mol, [indices[ident] for ident in refs]))
        state["measurements"] = measurements
    if ok and state.get("geometry_annotations"):
        from molecule_editor.crystal.figure_geometry import evaluate_geometry_annotation

        state["geometry_annotations"] = [evaluate_geometry_annotation(mol, item) for item in state["geometry_annotations"]]
        if any(item.get("status") == "unresolved" for item in state["geometry_annotations"]):
            ok = False
            notes.append("A geometry annotation contains unresolved target atoms.")
    unknown = sorted(set(checked) - {"format", "schema_version", "source", "state", "references", "camera", "view", "export", "extensions"})
    if unknown:
        notes.append("Unrecognized recipe fields were retained: " + ", ".join(unknown))
    return RecipeApplication(ok, state if ok else {}, checked["camera"], checked["view"], checked["export"],
                             tuple(evidence), tuple(notes), _remap(checked["extensions"], mapping) if ok else {})


def batch_target_identity(mol: Molecule) -> str:
    crystal = mol.metadata.get("crystal_structure")
    source = getattr(crystal, "metadata", {})
    payload = [source.get("cif_source_sha256"), source.get("data_block"), mol.name,
               [(atom.symbol, atom.pos()) for atom in mol.atoms], [(bond.i, bond.j, bond.order) for bond in mol.bonds]]
    return sha256(json.dumps(payload, sort_keys=True, allow_nan=False).encode()).hexdigest()


def run_recipe_batch(recipe: dict, targets: list[Molecule], directory: str | Path,
                     exporter: Callable[[Molecule, RecipeApplication, Path], None], *, retry_failed: bool = True,
                     should_cancel: Callable[[], bool] | None = None,
                     on_progress: Callable[[int, int], None] | None = None,
                     source_errors: list[dict] | None = None) -> dict:
    """Export each target atomically, retaining successful outputs across retries."""
    checked = validate_figure_recipe(recipe)
    recipe_hash = sha256(json.dumps(checked, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    manifest_path = folder / f"recipe-{recipe_hash[:16]}.json"
    manifest = {"format": "molevia-recipe-batch", "schema_version": 1, "recipe_sha256": recipe_hash, "items": {}}
    if manifest_path.exists():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (not isinstance(existing, dict) or existing.get("format") != manifest["format"]
                or existing.get("schema_version") != manifest["schema_version"]
                or existing.get("recipe_sha256") != recipe_hash or not isinstance(existing.get("items"), dict)):
            raise ValueError("The batch manifest does not match this recipe.")
        manifest = existing
    manifest["cancelled"] = False
    manifest["source_errors"] = _json_copy(source_errors or [])

    def save_manifest():
        _write_scene_bytes(manifest_path, json.dumps(manifest, ensure_ascii=False, sort_keys=True, allow_nan=False).encode())

    for number, mol in enumerate(targets):
        if should_cancel and should_cancel():
            manifest["cancelled"] = True
            break
        key = batch_target_identity(mol)
        previous = manifest["items"].get(key, {})
        output_name = previous.get("output", "")
        if not isinstance(output_name, str) or Path(output_name).name != output_name:
            raise ValueError("An output name in the batch manifest is invalid.")
        previous_output = folder / output_name
        if previous.get("status") in {"success", "staged"} and previous_output.is_file():
            checksum = sha256(previous_output.read_bytes()).hexdigest()
            if checksum == previous.get("sha256"):
                previous["status"] = "success"
                if on_progress:
                    on_progress(number + 1, len(targets))
                continue
            previous = {**previous, "status": "conflict", "error": "The completed output was modified after the batch."}
            manifest["items"][key] = previous
            continue
        if previous and not retry_failed:
            continue
        application = apply_figure_recipe(mol, checked)
        entry = {"name": mol.name, "status": "unresolved", "references": [asdict(item) for item in application.references],
                 "notes": list(application.notes)}
        target = folder / f"figure-{recipe_hash[:8]}-{key[:16]}.png"
        staging = target.with_name(f".{target.stem}.pending.png")
        try:
            if application.ok:
                if target.exists():
                    entry.update(status="conflict", error="An output already exists without a matching successful batch record.")
                else:
                    exporter(mol, application, staging)
                    if not staging.is_file() or staging.stat().st_size == 0:
                        raise OSError("The figure exporter did not produce an output.")
                    entry.update(status="staged", output=target.name, sha256=sha256(staging.read_bytes()).hexdigest())
                    manifest["items"][key] = entry
                    save_manifest()
                    staging.replace(target)
                    entry["status"] = "success"
        except (OSError, ValueError, RuntimeError) as exc:
            entry.update(status="failed", error=str(exc))
        finally:
            staging.unlink(missing_ok=True)
        manifest["items"][key] = entry
        save_manifest()
        if on_progress:
            on_progress(number + 1, len(targets))
    save_manifest()
    return manifest
