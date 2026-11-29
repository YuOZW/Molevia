"""Reproducible, proper rigid fits of explicitly identified displayed structures."""

from __future__ import annotations

from collections import Counter, defaultdict
from copy import copy, deepcopy
from hashlib import sha256
import json
from typing import Sequence

import numpy as np

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.overlay import kabsch_transform
from molecule_editor.crystal.figure_state import display_instance_ids


FIT_SCHEMA_VERSION = 1


def comparison_atom_ids(molecule: Molecule) -> list[str]:
    """Use the existing crystal image IDs and deterministic molecule IDs."""
    crystal_ids = display_instance_ids(molecule)
    if molecule.metadata.get("crystal_instances") and any(ident is None for ident in crystal_ids):
        raise ValueError("比較対象に解決できない結晶表示像があります。")
    prefix = ["molecule", molecule.metadata.get("crystal_scene_source_path", molecule.path), molecule.name]
    return [ident if ident is not None else json.dumps([*prefix, i, atom.symbol], ensure_ascii=False, separators=(",", ":"))
            for i, (atom, ident) in enumerate(zip(molecule.atoms, crystal_ids))]


def comparison_structure_hash(molecule: Molecule) -> str:
    payload = {
        "ids": comparison_atom_ids(molecule),
        "atoms": [(atom.symbol, *(float(value) for value in atom.pos()), float(atom.charge)) for atom in molecule.atoms],
        "bonds": [(int(bond.i), int(bond.j), int(bond.order), bond.provenance) for bond in molecule.bonds],
    }
    return sha256(json.dumps(payload, sort_keys=True, allow_nan=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def _selection(molecule: Molecule, indices: Sequence[int] | None) -> list[int]:
    chosen = list(indices) if indices is not None else [i for i, atom in enumerate(molecule.atoms) if atom.symbol not in {"H", "D", "T"}]
    if not chosen or len(set(chosen)) != len(chosen) or any(type(i) is not int or not 0 <= i < len(molecule.atoms) for i in chosen):
        raise ValueError("比較対象には重複のない有効な原子を選択してください。")
    ids = comparison_atom_ids(molecule)
    if len({ids[i] for i in chosen}) != len(chosen):
        raise ValueError("比較対象の表示像IDが一意ではありません。")
    return chosen


def _selected_graph(molecule: Molecule, selected: Sequence[int]) -> dict[int, dict[int, int]]:
    graph = {i: {} for i in selected}
    for bond in molecule.bonds:
        if bond.i in graph and bond.j in graph:
            graph[bond.i][bond.j] = bond.order
            graph[bond.j][bond.i] = bond.order
    return graph


def discover_atom_mapping(reference: Molecule, mobile: Molecule, *, reference_indices: Sequence[int] | None = None,
                          mobile_indices: Sequence[int] | None = None, max_candidates: int = 32) -> dict:
    """Expose label matches or bounded graph-equivalent correspondences.

    Ambiguous matches are returned as choices. The caller chooses a candidate
    or supplies an explicit ordered mapping before fitting.
    """
    if type(max_candidates) is not int or not 1 <= max_candidates <= 256:
        raise ValueError("対応候補の上限は1〜256にしてください。")
    ref = _selection(reference, reference_indices)
    mob = _selection(mobile, mobile_indices)
    output = {"status": "missing", "method": "element_and_bond_graph", "pairs": [], "candidates": [],
              "reference_indices": ref, "mobile_indices": mob, "unresolved": [], "truncated": False}
    if Counter(reference.atoms[i].symbol for i in ref) != Counter(mobile.atoms[i].symbol for i in mob):
        output["unresolved"] = ["選択集合の元素と原子数が一致しません。手動で部分対応を指定してください。"]
        return output
    ref_records = reference.metadata.get("crystal_instances") or []
    mob_records = mobile.metadata.get("crystal_instances") or []
    if len(ref_records) == len(reference.atoms) and len(mob_records) == len(mobile.atoms):
        lookup: dict[tuple, list[int]] = defaultdict(list)
        for i in mob:
            lookup[(mobile.atoms[i].symbol, mob_records[i].get("label"))].append(i)
        ref_keys = [(reference.atoms[i].symbol, ref_records[i].get("label")) for i in ref]
        if len(set(ref_keys)) == len(ref_keys) and all(key[1] and len(lookup[key]) == 1 for key in ref_keys):
            pairs = [[i, lookup[key][0]] for i, key in zip(ref, ref_keys)]
            output.update(status="resolved", method="unique_cif_labels", pairs=pairs, candidates=[pairs])
            return output

    # Keep graph construction and candidate enumeration bounded, including in large packings.
    if len(ref) > 256:
        output["unresolved"] = ["自動対応の対象が256原子を超えます。CIFラベルまたは手動の部分対応を指定してください。"]
        return output
    ref_graph, mob_graph = _selected_graph(reference, ref), _selected_graph(mobile, mob)
    choices = {i: [j for j in mob if reference.atoms[i].symbol == mobile.atoms[j].symbol
                  and Counter(ref_graph[i].values()) == Counter(mob_graph[j].values())] for i in ref}
    if any(not values for values in choices.values()):
        output["unresolved"] = ["選択集合の結合グラフが対応しません。手動対応を指定してください。"]
        return output
    order = sorted(ref, key=lambda i: (len(choices[i]), -len(ref_graph[i]), i))
    mappings, assigned, used = [], {}, set()
    examined = 0

    def search(depth: int) -> None:
        nonlocal examined
        if len(mappings) > max_candidates or examined >= 100_000:
            output["truncated"] = True
            return
        if depth == len(order):
            mappings.append([[i, assigned[i]] for i in ref])
            return
        i = order[depth]
        for j in choices[i]:
            examined += 1
            if j in used or any(ref_graph[i].get(other) != mob_graph[j].get(target) for other, target in assigned.items()):
                continue
            assigned[i] = j
            used.add(j)
            search(depth + 1)
            used.remove(j)
            del assigned[i]
            if output["truncated"]:
                return

    search(0)
    output["candidates"] = mappings[:max_candidates]
    if len(mappings) == 1 and not output["truncated"]:
        output.update(status="resolved", pairs=mappings[0])
    elif mappings:
        output["status"] = "ambiguous"
        output["unresolved"] = ["等価な原子対応が複数あります。採用する対応を選択してください。"]
    else:
        output["unresolved"] = ["有効な原子対応を特定できません。手動対応を指定してください。"]
    return output


def _pairs(reference: Molecule, mobile: Molecule, pairs: Sequence[Sequence[int]], *, minimum: int) -> list[tuple[int, int]]:
    result = []
    for pair in pairs:
        if not isinstance(pair, (tuple, list)) or len(pair) != 2 or any(type(i) is not int for i in pair):
            raise ValueError("原子対応は参照側と移動側の原子番号の組で指定してください。")
        i, j = pair
        if not 0 <= i < len(reference.atoms) or not 0 <= j < len(mobile.atoms):
            raise ValueError("原子対応に範囲外の原子番号があります。")
        result.append((i, j))
    if len(result) < minimum:
        raise ValueError(f"原子対応が{minimum}組以上必要です。")
    if len({i for i, _ in result}) != len(result) or len({j for _, j in result}) != len(result):
        raise ValueError("原子対応に重複があります。")
    return result


def _weights(values: Sequence[float] | None, count: int) -> np.ndarray:
    weights = np.ones(count) if values is None else np.asarray(values, dtype=np.float64)
    if weights.shape != (count,) or not np.isfinite(weights).all() or np.any(weights <= 0):
        raise ValueError("重みは対応原子数と同数の正の有限値を指定してください。")
    # Normalize before summing so very large finite weights cannot overflow.
    weights = weights / np.max(weights)
    return weights / weights.sum()


def _positions(molecule: Molecule, indices: Sequence[int]) -> np.ndarray:
    points = np.asarray([molecule.atoms[i].pos() for i in indices], dtype=np.float64)
    if not np.isfinite(points).all():
        raise ValueError("比較対象の座標に非有限値があります。")
    return points


def _weighted_rmsd(reference: np.ndarray, mobile: np.ndarray, weights: np.ndarray) -> float:
    return float(np.sqrt(np.sum(weights * np.sum((mobile - reference) ** 2, axis=1))))


def fit_crystal_structures(reference: Molecule, mobile: Molecule, fit_pairs: Sequence[Sequence[int]], *,
                           evaluation_pairs: Sequence[Sequence[int]] | None = None,
                           fit_weights: Sequence[float] | None = None,
                           evaluation_weights: Sequence[float] | None = None,
                           allow_element_mismatch: bool = False, mapping_method: str = "manual") -> dict:
    """Fit mobile onto reference with X @ rotation + translation, det(R)=+1."""
    fitted = _pairs(reference, mobile, fit_pairs, minimum=3)
    evaluated = _pairs(reference, mobile, fitted if evaluation_pairs is None else evaluation_pairs, minimum=1)
    mismatches = [(i, j) for i, j in dict.fromkeys([*fitted, *evaluated]) if reference.atoms[i].symbol != mobile.atoms[j].symbol]
    if mismatches and not allow_element_mismatch:
        raise ValueError("対応元素が一致しません。手動対応の元素差を明示的に許可してください。")
    fit_w = _weights(fit_weights, len(fitted))
    eval_w = _weights(evaluation_weights, len(evaluated))
    ref = _positions(reference, [i for i, _ in fitted])
    mob = _positions(mobile, [j for _, j in fitted])
    cref, cmob = fit_w @ ref, fit_w @ mob
    for points, center in ((ref, cref), (mob, cmob)):
        singular = np.linalg.svd((points - center) * np.sqrt(fit_w[:, None]), compute_uv=False)
        if singular[0] <= 1e-12 or singular[1] <= max(1e-12, singular[0] * 1e-10):
            raise ValueError("対応原子が共線または一致しているため回転を一意に決定できません。")
    if fit_weights is None:
        rotation, translation, _ = kabsch_transform(ref, mob)
    else:
        u, _, vt = np.linalg.svd(((mob - cmob) * fit_w[:, None]).T @ (ref - cref))
        correction = np.eye(3)
        correction[-1, -1] = 1 if np.linalg.det(u @ vt) >= 0 else -1
        rotation = u @ correction @ vt
        translation = cref - cmob @ rotation
    ref_ids, mob_ids = comparison_atom_ids(reference), comparison_atom_ids(mobile)

    def saved_pairs(pairs):
        return [{"reference_index": i, "mobile_index": j, "reference_id": ref_ids[i], "mobile_id": mob_ids[j]}
                for i, j in pairs]

    eval_ref = _positions(reference, [i for i, _ in evaluated])
    eval_mob = _positions(mobile, [j for _, j in evaluated]) @ rotation + translation
    result = {
        "schema_version": FIT_SCHEMA_VERSION, "kind": "molecular_rigid_fit", "mapping_method": str(mapping_method),
        "reference_name": reference.name, "mobile_name": mobile.name,
        "reference_hash": comparison_structure_hash(reference), "mobile_hash": comparison_structure_hash(mobile),
        "fit_pairs": saved_pairs(fitted), "evaluation_pairs": saved_pairs(evaluated),
        "fit_weights": fit_w.tolist(), "evaluation_weights": eval_w.tolist(),
        "fit_rmsd": _weighted_rmsd(ref, mob @ rotation + translation, fit_w),
        "evaluation_rmsd": _weighted_rmsd(eval_ref, eval_mob, eval_w), "unit": "Å",
        "rotation": rotation.tolist(), "translation": translation.tolist(),
        "coordinate_convention": "row_vector_xR_plus_t", "allow_reflection": False,
        "allow_element_mismatch": bool(allow_element_mismatch), "element_mismatches": [list(pair) for pair in mismatches],
    }
    validate_comparison_fit(result, reference=reference, mobile=mobile)
    return result


def resolve_fit_pairs(reference: Molecule, mobile: Molecule, saved_pairs: Sequence[dict]) -> list[tuple[int, int]]:
    ref_ids, mob_ids = comparison_atom_ids(reference), comparison_atom_ids(mobile)
    ref_lookup = {ident: i for i, ident in enumerate(ref_ids)}
    mob_lookup = {ident: i for i, ident in enumerate(mob_ids)}
    if len(ref_lookup) != len(ref_ids) or len(mob_lookup) != len(mob_ids):
        raise ValueError("原子の表示像IDが一意ではありません。")
    try:
        return [(ref_lookup[pair["reference_id"]], mob_lookup[pair["mobile_id"]]) for pair in saved_pairs]
    except (KeyError, TypeError) as exc:
        raise ValueError("保存された原子対応を解決できません。") from exc


def validate_comparison_fit(result: dict, *, reference: Molecule | None = None, mobile: Molecule | None = None) -> None:
    """Reject future schemas, reflections and unresolved/stale source references."""
    if not isinstance(result, dict):
        raise ValueError("剛体fitの保存データが不正です。")
    if type(result.get("schema_version")) is not int or result["schema_version"] != FIT_SCHEMA_VERSION:
        raise ValueError("未対応の剛体fit保存形式です。")
    if result.get("kind") != "molecular_rigid_fit" or result.get("coordinate_convention") != "row_vector_xR_plus_t" or result.get("allow_reflection") is not False:
        raise ValueError("剛体fitの種類または座標規約が不正です。")
    rotation = np.asarray(result.get("rotation"), dtype=np.float64)
    translation = np.asarray(result.get("translation"), dtype=np.float64)
    if rotation.shape != (3, 3) or translation.shape != (3,) or not np.isfinite(rotation).all() or not np.isfinite(translation).all():
        raise ValueError("剛体変換の値が不正です。")
    if not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-10, rtol=0) or not np.isclose(np.linalg.det(rotation), 1, atol=1e-10, rtol=0):
        raise ValueError("剛体変換には反射を含まない正規直交回転が必要です。")
    for key in ("fit_rmsd", "evaluation_rmsd"):
        value = result.get(key)
        if not isinstance(value, (int, float)) or not np.isfinite(value) or value < 0:
            raise ValueError("保存されたRMSDが不正です。")
    if result.get("unit") != "Å":
        raise ValueError("未対応のRMSD単位です。")
    for field, minimum in (("fit", 3), ("evaluation", 1)):
        saved = result.get(f"{field}_pairs")
        if not isinstance(saved, list) or len(saved) < minimum:
            raise ValueError("保存された原子対応が不足しています。")
        for side in ("reference", "mobile"):
            ids = [pair.get(f"{side}_id") if isinstance(pair, dict) else None for pair in saved]
            if any(not isinstance(ident, str) or not ident for ident in ids) or len(set(ids)) != len(ids):
                raise ValueError("保存された原子対応IDが不正です。")
        if not isinstance(result.get(f"{field}_weights"), list):
            raise ValueError("保存された比較重みがありません。")
        _weights(result[f"{field}_weights"], len(saved))
    for molecule, name in ((reference, "reference"), (mobile, "mobile")):
        if molecule is not None and comparison_structure_hash(molecule) != result.get(f"{name}_hash"):
            raise ValueError("保存時から比較対象の構造が変更されています。")
    if reference is not None and mobile is not None:
        for field, minimum in (("fit", 3), ("evaluation", 1)):
            pairs = _pairs(reference, mobile, resolve_fit_pairs(reference, mobile, result.get(f"{field}_pairs") or ()), minimum=minimum)
            weights = _weights(result.get(f"{field}_weights"), len(pairs))
            ref = _positions(reference, [i for i, _ in pairs])
            mob = _positions(mobile, [j for _, j in pairs]) @ rotation + translation
            if not np.isclose(_weighted_rmsd(ref, mob, weights), result[f"{field}_rmsd"], atol=1e-9, rtol=1e-9):
                raise ValueError("保存されたRMSDと原子対応・変換が一致しません。")


def transform_mobile_structure(mobile: Molecule, result: dict) -> Molecule:
    """Return a derived display, retaining the original crystal and IDs as provenance."""
    validate_comparison_fit(result, mobile=mobile)
    rotation, translation = np.asarray(result["rotation"]), np.asarray(result["translation"])
    derived = copy(mobile)
    derived.atoms = [Atom(atom.symbol, *(np.asarray(atom.pos()) @ rotation + translation), atom.charge) for atom in mobile.atoms]
    derived.bonds = [Bond(bond.i, bond.j, bond.order, provenance=bond.provenance) for bond in mobile.bonds]
    derived.metadata = {key: deepcopy(value) for key, value in mobile.metadata.items() if not key.startswith("_") and key != "crystal_structure"}
    crystal = mobile.metadata.get("crystal_structure")
    if crystal is not None:
        derived.metadata["crystal_structure"] = crystal
    records = derived.metadata.get("crystal_instances") or []
    matrix_data = (mobile.metadata.get("crystal_unit_cell") or {}).get("frac_to_cart")
    for index, record in enumerate(records):
        record["cart"] = list(derived.atoms[index].pos())
        if record.get("uij") is None:
            continue
        from molecule_editor.crystal.adp import cif_u_to_cartesian, transform_cartesian_adp

        tensor = np.asarray(record["uij"], dtype=np.float64)
        basis = record.get("uij_basis", mobile.metadata.get("adp_basis", "cif" if matrix_data is not None else "cartesian"))
        if basis == "cif":
            if matrix_data is None or crystal is None:
                raise ValueError("ADP変換に必要な元の単位胞または対称操作がありません。")
            tensor = cif_u_to_cartesian(tensor, matrix_data)
            operation = crystal.symmetry_ops[record["symop_index"]].rotation
            tensor = transform_cartesian_adp(tensor, matrix_data, operation)
        elif basis != "cartesian":
            raise ValueError("未対応のADP座標基底です。")
        record["uij"] = (rotation.T @ tensor @ rotation).tolist()
        record["uij_basis"] = "cartesian"
    derived.metadata["crystal_comparison_transform"] = deepcopy(result)
    derived.metadata["comparison_source_positions"] = [list(atom.pos()) for atom in mobile.atoms]
    derived.read_only = True
    return derived
