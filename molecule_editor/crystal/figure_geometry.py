"""Defined crystal geometry with persistent displayed-atom references."""

from __future__ import annotations

from typing import Sequence

import numpy as np

from molecule_editor.core.models import Molecule


def least_squares_plane(points: Sequence[Sequence[float]]) -> dict:
    coordinates = np.asarray(points, dtype=float)
    if coordinates.ndim != 2 or coordinates.shape[1] != 3 or not len(coordinates) or not np.isfinite(coordinates).all():
        raise ValueError("有限な3次元座標を選択してください。")
    center = coordinates.mean(axis=0)
    result = {"centroid": center.tolist(), "normal": None, "rms_deviation": None, "status": "undefined"}
    if len(coordinates) < 3:
        result["reason"] = "平面には3原子以上が必要です。"
        return result
    centered = coordinates - center
    _, values, vectors = np.linalg.svd(centered, full_matrices=False)
    threshold = max(float(values[0]), 1.0) * 1e-10
    if values[1] <= threshold or abs(values[1] - values[2]) <= threshold:
        result["reason"] = "共線または縮退した配置のため平面法線を定められません。"
        return result
    normal = vectors[-1]
    pivot = int(np.argmax(np.abs(normal)))
    if normal[pivot] < 0:
        normal = -normal
    result.update(normal=normal.tolist(), rms_deviation=float(np.sqrt(np.mean((centered @ normal) ** 2))), status="defined")
    return result


def compare_planes(first: dict, second: dict, *, parallel_tolerance_deg: float = 1.0) -> dict:
    delta = np.asarray(second["centroid"]) - first["centroid"]
    result = {"centroid_distance": float(np.linalg.norm(delta)), "plane_angle": None,
              "first_to_second_plane": None, "second_to_first_plane": None,
              "normal_component": None, "in_plane_slip": None, "parallel_spacing": None,
              "parallel_tolerance_deg": float(parallel_tolerance_deg), "status": "undefined"}
    if first.get("normal") is None or second.get("normal") is None:
        result["reason"] = "比較する平面の法線が未定義です。"
        return result
    n1, n2 = np.asarray(first["normal"]), np.asarray(second["normal"])
    angle = float(np.degrees(np.arccos(np.clip(abs(n1 @ n2), 0, 1))))
    component = float(abs(delta @ n1))
    result.update(plane_angle=angle, first_to_second_plane=float(abs(delta @ n2)),
                  second_to_first_plane=component, normal_component=component,
                  in_plane_slip=float(np.sqrt(max(float(delta @ delta) - component ** 2, 0))), status="defined")
    if angle <= parallel_tolerance_deg:
        result["parallel_spacing"] = component
    return result


def projected_twist(first_axis, second_axis, reference_normal) -> float | None:
    first, second, normal = (np.asarray(vector, dtype=float) for vector in (first_axis, second_axis, reference_normal))
    if any(vector.shape != (3,) or not np.isfinite(vector).all() for vector in (first, second, normal)):
        return None
    length = np.linalg.norm(normal)
    if length <= 1e-12:
        return None
    normal = normal / length
    first = first - (first @ normal) * normal
    second = second - (second @ normal) * normal
    if min(np.linalg.norm(first), np.linalg.norm(second)) <= 1e-12:
        return None
    return float(np.degrees(np.arctan2(normal @ np.cross(first, second), first @ second)))


def _group(mol: Molecule, indices: Sequence[int], *, name: str, provenance: str) -> dict:
    from molecule_editor.crystal.figure_state import display_instance_ids

    ordered = list(dict.fromkeys(int(index) for index in indices))
    if not ordered or any(not 0 <= index < len(mol.atoms) for index in ordered):
        raise ValueError("対象原子を選択してください。")
    ids = display_instance_ids(mol)
    if any(ids[index] is None for index in ordered):
        raise ValueError("選択原子の表示像を解決できません。")
    return {"name": name, "instances": [ids[index] for index in ordered], "selection_source": provenance}


def build_geometry_annotation(mol: Molecule, indices: Sequence[int], *, kind: str = "plane", name: str = "", provenance: str = "manual") -> dict:
    if kind not in {"centroid", "plane"}:
        raise ValueError("幾何注釈の種類を確認してください。")
    group = _group(mol, indices, name=name, provenance=provenance)
    record = {"kind": kind, "name": name, "groups": [group], "units": {"distance": "Å", "angle": "°"},
              "definition": "equal-weight Cartesian centroid and least-squares plane; deterministic normal sign"}
    return evaluate_geometry_annotation(mol, record)


def build_plane_comparison(mol: Molecule, first: dict, second: dict, *, name: str = "", twist: bool = False) -> dict:
    groups = [record["groups"][0] for record in (first, second)]
    record = {"kind": "projected_twist" if twist else "plane_pair", "name": name, "groups": groups,
              "units": {"distance": "Å", "angle": "°"}, "parallel_tolerance_deg": 1.0,
              "definition": "acute unoriented plane/herringbone angle; normal component and slip relative to first plane",
              "twist_definition": "ordered first-to-second atom axes projected onto first plane; right-handed signed angle [-180,180]"}
    return evaluate_geometry_annotation(mol, record)


def evaluate_geometry_annotation(mol: Molecule, record: dict) -> dict:
    from molecule_editor.crystal.figure_state import display_instance_ids

    by_id = {ident: index for index, ident in enumerate(display_instance_ids(mol)) if ident is not None}
    groups = record.get("groups") or []
    coordinates = []
    indices = []
    for group in groups:
        resolved = [by_id.get(ident) for ident in group.get("instances", ())]
        if not resolved or any(index is None for index in resolved):
            return {**record, "status": "unresolved", "text": "未解決の幾何注釈", "values": {}, "points": []}
        indices.append(resolved)
        coordinates.append([mol.atoms[index].pos() for index in resolved])
    planes = [least_squares_plane(points) for points in coordinates]
    if not planes:
        return {**record, "status": "unresolved", "text": "未解決の幾何注釈", "values": {}, "points": []}
    kind = record.get("kind")
    name = str(record.get("name") or "")
    if kind == "centroid":
        values = {"centroid": planes[0]["centroid"]}
        text = f"{name} centroid / Å " + ", ".join(f"{value:.3f}" for value in values["centroid"])
        status = "defined"
    elif kind == "plane":
        values = planes[0]
        status = values["status"]
        text = f"{name} plane RMS {values['rms_deviation']:.4f} Å" if status == "defined" else f"{name} plane undefined"
    else:
        if len(planes) != 2:
            raise ValueError("平面比較には2つの原子集合が必要です。")
        values = compare_planes(*planes, parallel_tolerance_deg=float(record.get("parallel_tolerance_deg", 1)))
        status = values["status"]
        if kind == "projected_twist":
            angle = None
            if all(len(points) >= 2 for points in coordinates) and planes[0]["normal"] is not None:
                axes = [np.asarray(points[1]) - points[0] for points in coordinates]
                angle = projected_twist(*axes, planes[0]["normal"])
            values["projected_twist"] = angle
            status = "defined" if angle is not None else "undefined"
            text = f"{name} projected twist {angle:.2f}°" if angle is not None else f"{name} projected twist undefined"
        elif status == "defined":
            text = (f"{name} θ {values['plane_angle']:.2f}°  d {values['centroid_distance']:.3f} Å  "
                    f"d⊥ {values['normal_component']:.3f} Å  slip {values['in_plane_slip']:.3f} Å")
        else:
            text = f"{name} plane comparison undefined"
    return {**record, "status": status, "values": values, "planes": planes,
            "points": [plane["centroid"] for plane in planes], "text": text.strip(), "resolved_indices": indices}


def automatic_ring_groups(mol: Molecule) -> list[dict]:
    from molecule_editor.crystal.analysis import find_small_rings

    return [{**_group(mol, ring, name=f"Ring {index + 1}", provenance="bond_graph_5_6_cycle_and_planarity"),
             "aromaticity": "unassigned", "criteria": {"cycle_sizes": [5, 6], "max_rms_plane_deviation": 0.25}}
            for index, ring in enumerate(find_small_rings(mol))]
