from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from hashlib import sha256
import json
from itertools import combinations
from math import asin, atan2, cos, degrees, radians, sin, sqrt
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.overlay import make_overlay_molecule
from molecule_editor.core.parser_progress import check_parser_cancelled, report_parser_progress
from molecule_editor.native.analysis import halogen_bonds_native, hydrogen_bonds_native, short_contacts_native

ATOMIC_NUMBERS: Dict[str, int] = {
    "H": 1, "He": 2, "Li": 3, "Be": 4, "B": 5, "C": 6, "N": 7, "O": 8, "F": 9, "Ne": 10,
    "Na": 11, "Mg": 12, "Al": 13, "Si": 14, "P": 15, "S": 16, "Cl": 17, "Ar": 18,
    "K": 19, "Ca": 20, "Sc": 21, "Ti": 22, "V": 23, "Cr": 24, "Mn": 25, "Fe": 26, "Co": 27, "Ni": 28, "Cu": 29, "Zn": 30,
    "Ga": 31, "Ge": 32, "As": 33, "Se": 34, "Br": 35, "Kr": 36, "Rb": 37, "Sr": 38, "Y": 39, "Zr": 40, "Nb": 41,
    "Mo": 42, "Tc": 43, "Ru": 44, "Rh": 45, "Pd": 46, "Ag": 47, "Cd": 48, "In": 49, "Sn": 50, "Sb": 51, "Te": 52,
    "I": 53, "Xe": 54, "Cs": 55, "Ba": 56, "La": 57, "Ce": 58, "Pr": 59, "Nd": 60, "Sm": 62, "Eu": 63, "Gd": 64,
    "Tb": 65, "Dy": 66, "Ho": 67, "Er": 68, "Tm": 69, "Yb": 70, "Lu": 71, "Hf": 72, "Ta": 73, "W": 74, "Re": 75,
    "Os": 76, "Ir": 77, "Pt": 78, "Au": 79, "Hg": 80, "Tl": 81, "Pb": 82, "Bi": 83, "Po": 84, "At": 85, "Rn": 86,
}

VDW_RADII: Dict[str, float] = {
    "H": 1.20, "B": 1.92, "C": 1.70, "N": 1.55, "O": 1.52, "F": 1.47,
    "Si": 2.10, "P": 1.80, "S": 1.80, "Cl": 1.75, "Br": 1.85, "I": 1.98,
}

HBOND_DONORS = {"N", "O", "S"}
HBOND_ACCEPTORS = {"N", "O", "S", "F", "Cl", "Br", "I"}
HALOGENS = {"Cl", "Br", "I"}
PI_ATOMS = {"C", "N", "O", "S"}


def _ckdtree(points):  # noqa: ANN001, ANN202
    from scipy.spatial import cKDTree

    return cKDTree(points)


def atom_positions(mol: Molecule) -> np.ndarray:
    return np.asarray([[a.x, a.y, a.z] for a in mol.atoms], dtype=np.float64)


def vdw_radius(symbol: str) -> float:
    return float(VDW_RADII.get(str(symbol), 1.75))


def atomic_number(symbol: str) -> int:
    return int(ATOMIC_NUMBERS.get(str(symbol), 0))


def bond_adjacency(mol: Molecule) -> List[List[int]]:
    adj: List[List[int]] = [[] for _ in mol.atoms]
    for b in mol.bonds:
        i, j = int(b.i), int(b.j)
        if 0 <= i < len(adj) and 0 <= j < len(adj):
            adj[i].append(j)
            adj[j].append(i)
    return adj


def bond_pairs(mol: Molecule) -> set[tuple[int, int]]:
    out: set[tuple[int, int]] = set()
    for b in mol.bonds:
        i, j = sorted((int(b.i), int(b.j)))
        out.add((i, j))
    return out


def angle_degrees(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> float:
    v1 = a - b
    v2 = c - b
    n1 = float(np.linalg.norm(v1))
    n2 = float(np.linalg.norm(v2))
    if n1 < 1.0e-12 or n2 < 1.0e-12:
        return 0.0
    cosang = float(np.dot(v1, v2) / (n1 * n2))
    return float(degrees(np.arccos(np.clip(cosang, -1.0, 1.0))))


def component_ids(mol: Molecule) -> List[int]:
    metadata_ids = mol.metadata.get("crystal_component_ids") if hasattr(mol, "metadata") else None
    if isinstance(metadata_ids, (list, tuple)) and len(metadata_ids) == len(mol.atoms):
        try:
            return [int(x) for x in metadata_ids]
        except Exception:
            pass
    adj = bond_adjacency(mol)
    comp = [-1] * len(mol.atoms)
    cid = 0
    for start in range(len(mol.atoms)):
        if comp[start] >= 0:
            continue
        comp[start] = cid
        q: deque[int] = deque([start])
        while q:
            i = q.popleft()
            for j in adj[i]:
                if comp[j] < 0:
                    comp[j] = cid
                    q.append(j)
        cid += 1
    return comp


def _detect_hydrogen_bond_candidates(
    mol: Molecule, max_results: int = 2000, *, max_ha: float = 2.75,
    max_da: float = 3.45, min_angle: float = 120.0, options=None,
) -> List[Dict[str, Any]]:
    pos = atom_positions(mol)
    adj = bond_adjacency(mol)
    comps = component_ids(mol)
    results: List[Dict[str, Any]] = []
    acceptors = [i for i, a in enumerate(mol.atoms) if a.symbol in HBOND_ACCEPTORS]
    if not acceptors:
        return results
    bonded = bond_pairs(mol)
    donor_h_pairs = [
        (d_idx, h_idx)
        for d_idx, atom in enumerate(mol.atoms)
        if atom.symbol in HBOND_DONORS
        for h_idx in adj[d_idx]
        if mol.atoms[h_idx].symbol == "H"
    ]
    native_records = hydrogen_bonds_native(
        pos,
        donor_h_pairs,
        acceptors,
        bonded,
        comps,
        max_results=int(max_results),
    ) if (max_ha, max_da, min_angle) == (2.75, 3.45, 120.0) else None
    check_parser_cancelled(options, phase="crystal_hbond_candidates")
    if native_records is not None:
        for rec in np.asarray(native_records, dtype=np.float64).reshape((-1, 7)):
            d_idx = int(rec[0])
            h_idx = int(rec[1])
            a_idx = int(rec[2])
            h_a = float(rec[3])
            _d_a = float(rec[4])
            dha = float(rec[5])
            intermolecular = bool(int(rec[6]))
            results.append({
                "type": "hbond",
                "label": f"D-H···A {d_idx+1}-{h_idx+1}···{a_idx+1}: H···A={h_a:.2f} Å, ∠={dha:.0f}°",
                "atoms": (d_idx, h_idx, a_idx),
                "line": (h_idx, a_idx),
                "distance": h_a,
                "donor_acceptor_distance": _d_a,
                "angle": dha,
                "intermolecular": intermolecular,
            })
        return results
    acc_tree = _ckdtree(pos[acceptors])
    for index, (d_idx, h_idx) in enumerate(donor_h_pairs):
        if options is not None and index % 128 == 0:
            check_parser_cancelled(options, phase="crystal_hbond_candidates")
        near = acc_tree.query_ball_point(pos[h_idx], r=max_ha)
        for local_a in near:
            a_idx = int(acceptors[local_a])
            if a_idx in {d_idx, h_idx}:
                continue
            if tuple(sorted((d_idx, a_idx))) in bonded or tuple(sorted((h_idx, a_idx))) in bonded:
                continue
            h_a = float(np.linalg.norm(pos[h_idx] - pos[a_idx]))
            d_a = float(np.linalg.norm(pos[d_idx] - pos[a_idx]))
            dha = angle_degrees(pos[d_idx], pos[h_idx], pos[a_idx])
            if h_a <= max_ha and d_a <= max_da and dha >= min_angle:
                results.append({
                    "type": "hbond",
                    "label": f"D-H···A {d_idx+1}-{h_idx+1}···{a_idx+1}: H···A={h_a:.2f} Å, ∠={dha:.0f}°",
                    "atoms": (d_idx, h_idx, a_idx),
                    "line": (h_idx, a_idx),
                    "distance": h_a,
                    "donor_acceptor_distance": d_a,
                    "angle": dha,
                    "intermolecular": comps[d_idx] != comps[a_idx],
                })
                if len(results) >= max_results:
                    return results
    return results


def _locally_exclusive_contact(mol: Molecule, indices: Sequence[int]) -> bool:
    records = mol.metadata.get("crystal_instances") or []
    if len(records) != len(mol.atoms):
        return False
    for i, j in combinations(indices, 2):
        first, second = records[i], records[j]
        assembly = first.get("disorder_assembly")
        groups = first.get("disorder_group"), second.get("disorder_group")
        same_image = (first.get("symop_index"), tuple(first.get("disorder_assembly_shift") or first.get("display_cell_shift", first.get("cell_shift", ())))) == (second.get("symop_index"), tuple(second.get("disorder_assembly_shift") or second.get("display_cell_shift", second.get("cell_shift", ()))))
        if same_image and assembly and assembly == second.get("disorder_assembly") and all(group not in (None, "", "0", ".", "?") for group in groups) and groups[0] != groups[1]:
            return True
    return False


def detect_hydrogen_bonds(
    mol: Molecule, max_results: int = 2000, *, include_reported: bool = True,
    include_candidates: bool = True, max_ha: float = 2.75,
    max_da: float = 3.45, min_angle: float = 120.0, options=None,
) -> List[Dict[str, Any]]:
    """Return reported contacts and separately identified geometric candidates."""
    from molecule_editor.crystal.reported_contacts import reported_hydrogen_bonds

    results = reported_hydrogen_bonds(mol, options=options) if include_reported else []
    if not include_candidates or max_results <= 0:
        return results
    limits = (float(max_ha), float(max_da), float(min_angle))
    if not all(np.isfinite(limits)) or min(limits[:2]) <= 0 or not 0 <= limits[2] <= 180:
        raise ValueError("Hydrogen-bond candidate distances and angle are invalid.")
    criteria = {"max_ha": limits[0], "max_da": limits[1], "min_angle": limits[2], "donors": sorted(HBOND_DONORS), "acceptors": sorted(HBOND_ACCEPTORS)}
    candidates = _detect_hydrogen_bond_candidates(mol, max_results, max_ha=limits[0], max_da=limits[1], min_angle=limits[2], options=options)
    if not any(atom.symbol in {"H", "D"} for atom in mol.atoms):
        candidates = _donor_acceptor_proximities(mol, max_results, limits[1])
    for candidate in candidates:
        if _locally_exclusive_contact(mol, candidate["atoms"]):
            continue
        candidate.update(source="geometry_candidate", criteria=dict(criteria))
        candidate.setdefault("status", "candidate")
        candidate["label"] = "幾何候補 " + candidate["label"]
        candidate["recalculated_values"] = {"distance_ha": candidate["distance"] if candidate["angle"] is not None else None, "distance_da": candidate["donor_acceptor_distance"], "angle_dha": candidate["angle"]}
        records = mol.metadata.get("crystal_instances") or []
        identities = [[records[index].get("site_index"), records[index].get("symop_index"), records[index].get("cell_shift")] for index in candidate["atoms"]] if len(records) == len(mol.atoms) else list(candidate["atoms"])
        crystal = mol.metadata.get("crystal_structure")
        source = getattr(crystal, "metadata", {})
        identity = [source.get("cif_source_sha256"), source.get("data_block"), identities, criteria]
        candidate["contact_id"] = "candidate:" + sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        results.append(candidate)
    return results


def _donor_acceptor_proximities(mol: Molecule, max_results: int, max_da: float) -> list[dict]:
    """Describe proximity when the input contains no hydrogen coordinates."""
    positions = atom_positions(mol)
    indices = [index for index, atom in enumerate(mol.atoms) if atom.symbol in HBOND_DONORS & HBOND_ACCEPTORS]
    if not indices:
        return []
    tree = _ckdtree(positions[indices])
    bonded = bond_pairs(mol)
    components = component_ids(mol)
    output = []
    for local_i, local_j in sorted(tree.query_pairs(max_da)):
        i, j = indices[local_i], indices[local_j]
        if (min(i, j), max(i, j)) in bonded or components[i] == components[j]:
            continue
        distance = float(np.linalg.norm(positions[i] - positions[j]))
        if distance <= 1e-12:
            continue
        output.append({"type": "hbond", "classification": "donor_acceptor_proximity", "label": f"D···A近接 {i+1}···{j+1}: {distance:.2f} Å（H座標なし）", "status": "hydrogen_coordinates_unavailable", "atoms": (i, j), "line": (i, j), "distance": distance, "donor_acceptor_distance": distance, "angle": None, "intermolecular": True})
        if len(output) >= max_results:
            break
    return output


def detect_short_contacts(
    mol: Molecule, tolerance: float = 0.10, max_results: int = 2500,
    *, intermolecular_only: bool | None = None, options=None,
) -> List[Dict[str, Any]]:
    pos = atom_positions(mol)
    n = len(mol.atoms)
    if n < 2:
        return []
    crystal_view = bool(mol.metadata.get("crystal_view") or mol.metadata.get("crystal_structure") or mol.source_format == "cif")
    only_inter = crystal_view if intermolecular_only is None else bool(intermolecular_only)
    components = component_ids(mol)
    has_disorder = any(record.get("disorder_group") not in (None, "", "0", ".", "?") for record in (mol.metadata.get("crystal_instances") or []))
    bonded = bond_pairs(mol)
    adj = bond_adjacency(mol)
    one_three: set[tuple[int, int]] = set()
    for i, neigh in enumerate(adj):
        for j in neigh:
            for k in adj[j]:
                if i != k:
                    one_three.add(tuple(sorted((i, k))))
    results: List[Dict[str, Any]] = []
    native_records = short_contacts_native(
        pos,
        [vdw_radius(atom.symbol) for atom in mol.atoms],
        bonded,
        one_three,
        tolerance=float(tolerance),
        max_results=int(max_results),
    ) if not only_inter and not has_disorder else None
    check_parser_cancelled(options, phase="crystal_short_contacts")
    if native_records is not None:
        for rec in np.asarray(native_records, dtype=np.float64).reshape((-1, 4)):
            i = int(rec[0])
            j = int(rec[1])
            d = float(rec[2])
            cutoff = float(rec[3])
            a, b = mol.atoms[i], mol.atoms[j]
            results.append({
                "type": "short_contact",
                "label": f"{a.symbol}{i+1}···{b.symbol}{j+1}: {d:.2f} Å < vdW {cutoff:.2f} Å",
                "atoms": (i, j),
                "line": (i, j),
                "distance": d,
                "vdw_cutoff": cutoff,
                "intermolecular": components[i] != components[j],
                "source": "geometry_candidate",
                "status": "candidate",
                "criteria": {"radius_table": "Molevia VDW_RADII", "tolerance_subtracted_angstrom": float(tolerance), "intermolecular_only": only_inter, "exclude_bond_graph_distances": [1, 2]},
            })
        return results
    tree = _ckdtree(pos)
    for index, (i, j) in enumerate(tree.query_pairs(r=4.2)):
        if options is not None and index % 256 == 0:
            check_parser_cancelled(options, phase="crystal_short_contacts")
        key = tuple(sorted((int(i), int(j))))
        if key in bonded or key in one_three:
            continue
        if only_inter and components[int(i)] == components[int(j)]:
            continue
        if _locally_exclusive_contact(mol, (int(i), int(j))):
            continue
        a, b = mol.atoms[int(i)], mol.atoms[int(j)]
        d = float(np.linalg.norm(pos[int(i)] - pos[int(j)]))
        cutoff = vdw_radius(a.symbol) + vdw_radius(b.symbol) - float(tolerance)
        if d < cutoff:
            results.append({
                "type": "short_contact",
                "label": f"{a.symbol}{i+1}···{b.symbol}{j+1}: {d:.2f} Å < vdW {cutoff:.2f} Å",
                "atoms": (int(i), int(j)),
                "line": (int(i), int(j)),
                "distance": d,
                "vdw_cutoff": cutoff,
                "intermolecular": components[int(i)] != components[int(j)],
                "source": "geometry_candidate",
                "status": "candidate",
                "criteria": {"radius_table": "Molevia VDW_RADII", "tolerance_subtracted_angstrom": float(tolerance), "intermolecular_only": only_inter, "exclude_bond_graph_distances": [1, 2]},
            })
            if len(results) >= max_results:
                return results
    return results


def default_contact_criteria(criteria=None) -> dict:
    defaults = {
        "halogen_bond": {"vdw_tolerance": 0.15, "min_angle": 145.0},
        "pi_pi": {"min_centroid_distance": 2.8, "max_centroid_distance": 5.2,
                  "max_plane_angle": 30.0, "max_normal_distance": 4.0, "max_slip": 2.2},
    }
    for family, values in defaults.items():
        saved = criteria.get(family) if isinstance(criteria, dict) else None
        if isinstance(saved, dict):
            for key in values:
                if key in saved:
                    value = float(saved[key])
                    if not np.isfinite(value):
                        raise ValueError("接触候補の条件に有限値を指定してください。")
                    values[key] = value
    pi, halogen = defaults["pi_pi"], defaults["halogen_bond"]
    if not (0 <= pi["min_centroid_distance"] <= pi["max_centroid_distance"] and 0 <= pi["max_plane_angle"] <= 90
            and min(pi["max_normal_distance"], pi["max_slip"]) >= 0 and -1 <= halogen["vdw_tolerance"] <= 5
            and 0 <= halogen["min_angle"] <= 180):
        raise ValueError("接触候補の距離・角度条件を確認してください。")
    return defaults


def detect_halogen_bonds(mol: Molecule, max_results: int = 1000, *, criteria=None, options=None) -> List[Dict[str, Any]]:
    limits = default_contact_criteria(criteria)["halogen_bond"]
    evidence = {**limits, "radius_table": "Molevia VDW_RADII", "donors": ["C", "N", "S", "P", "Si"],
                "halogens": sorted(HALOGENS), "acceptors": sorted(HBOND_ACCEPTORS - HALOGENS),
                "excluded": ["directly_bonded_endpoints", "locally_exclusive_disorder"]}
    pos = atom_positions(mol)
    adj = bond_adjacency(mol)
    bonded = bond_pairs(mol)
    acceptors = [i for i, a in enumerate(mol.atoms) if a.symbol in HBOND_ACCEPTORS and a.symbol not in HALOGENS]
    if not acceptors:
        return []
    donor_x_pairs: list[tuple[int, int]] = []
    for x_idx, atom in enumerate(mol.atoms):
        if atom.symbol not in HALOGENS:
            continue
        donors = [j for j in adj[x_idx] if mol.atoms[j].symbol in {"C", "N", "S", "P", "Si"}]
        for d_idx in donors[:2]:
            donor_x_pairs.append((d_idx, x_idx))
    native_records = halogen_bonds_native(
        pos,
        donor_x_pairs,
        acceptors,
        [vdw_radius(atom.symbol) for atom in mol.atoms],
        bonded,
        max_results=int(max_results),
    ) if limits == default_contact_criteria()["halogen_bond"] else None
    check_parser_cancelled(options, phase="crystal_halogen_candidates")
    results: List[Dict[str, Any]] = []
    components = component_ids(mol)
    if native_records is not None:
        for rec in np.asarray(native_records, dtype=np.float64).reshape((-1, 6)):
            d_idx = int(rec[0])
            x_idx = int(rec[1])
            a_idx = int(rec[2])
            dist = float(rec[3])
            angle = float(rec[4])
            _cutoff = float(rec[5])
            if _locally_exclusive_contact(mol, (d_idx, x_idx, a_idx)):
                continue
            atom = mol.atoms[x_idx]
            results.append({
                "type": "halogen_bond",
                "label": f"{mol.atoms[d_idx].symbol}{d_idx+1}-{atom.symbol}{x_idx+1}···{mol.atoms[a_idx].symbol}{a_idx+1}: {dist:.2f} Å, ∠={angle:.0f}°",
                "atoms": (d_idx, x_idx, a_idx),
                "line": (x_idx, a_idx),
                "distance": dist,
                "angle": angle,
                "source": "geometry_candidate", "status": "candidate", "criteria": dict(evidence),
                "intermolecular": components[x_idx] != components[a_idx],
            })
        return results
    acc_tree = _ckdtree(pos[acceptors])
    max_cutoff = (max(vdw_radius(mol.atoms[x].symbol) for _, x in donor_x_pairs)
                  + max(vdw_radius(mol.atoms[a].symbol) for a in acceptors) + limits["vdw_tolerance"]) if donor_x_pairs else 0
    for pair_index, (d_idx, x_idx) in enumerate(donor_x_pairs):
        if pair_index % 128 == 0:
            check_parser_cancelled(options, phase="crystal_halogen_candidates")
        near = acc_tree.query_ball_point(pos[x_idx], r=max_cutoff)
        for local_a in near:
            a_idx = int(acceptors[local_a])
            if a_idx in {x_idx, d_idx}:
                continue
            if tuple(sorted((x_idx, a_idx))) in bonded:
                continue
            if _locally_exclusive_contact(mol, (d_idx, x_idx, a_idx)):
                continue
            dist = float(np.linalg.norm(pos[x_idx] - pos[a_idx]))
            angle = angle_degrees(pos[d_idx], pos[x_idx], pos[a_idx])
            cutoff = vdw_radius(mol.atoms[x_idx].symbol) + vdw_radius(mol.atoms[a_idx].symbol) + limits["vdw_tolerance"]
            if dist <= cutoff and angle >= limits["min_angle"]:
                results.append({
                    "type": "halogen_bond",
                    "label": f"{mol.atoms[d_idx].symbol}{d_idx+1}-{mol.atoms[x_idx].symbol}{x_idx+1}···{mol.atoms[a_idx].symbol}{a_idx+1}: {dist:.2f} Å, ∠={angle:.0f}°",
                    "atoms": (d_idx, x_idx, a_idx),
                    "line": (x_idx, a_idx),
                    "distance": dist,
                    "angle": angle,
                    "source": "geometry_candidate", "status": "candidate", "criteria": dict(evidence),
                    "intermolecular": components[x_idx] != components[a_idx],
                })
                if len(results) >= max_results:
                    return results
    return results

def _canonical_cycle(cycle: Sequence[int]) -> tuple[int, ...]:
    c = list(cycle)
    n = len(c)
    rotations = []
    for seq in (c, list(reversed(c))):
        for k in range(n):
            rotations.append(tuple(seq[k:] + seq[:k]))
    return min(rotations)


def find_small_rings(mol: Molecule, min_size: int = 5, max_size: int = 6, max_rings: int = 128) -> List[List[int]]:
    adj = bond_adjacency(mol)
    seen: set[tuple[int, ...]] = set()
    rings: List[List[int]] = []
    n = len(mol.atoms)

    def dfs(start: int, current: int, path: List[int]) -> None:
        if len(rings) >= max_rings:
            return
        if len(path) > max_size:
            return
        for nb in adj[current]:
            if nb == start and len(path) >= min_size:
                key = _canonical_cycle(path)
                if key not in seen:
                    seen.add(key)
                    rings.append(list(key))
                continue
            if nb < start or nb in path:
                continue
            if mol.atoms[nb].symbol not in PI_ATOMS:
                continue
            dfs(start, nb, path + [nb])

    for start in range(n):
        if mol.atoms[start].symbol not in PI_ATOMS:
            continue
        dfs(start, start, [start])
        if len(rings) >= max_rings:
            break
    # Prefer rings that contain at least four C/N atoms and are roughly planar.
    pos = atom_positions(mol)
    filtered: List[List[int]] = []
    for ring in rings:
        symbols = [mol.atoms[i].symbol for i in ring]
        if sum(1 for s in symbols if s in {"C", "N"}) < 4:
            continue
        pts = pos[np.asarray(ring, dtype=np.int64)]
        if len(pts) >= 3:
            centered = pts - pts.mean(axis=0)
            try:
                _, _, vh = np.linalg.svd(centered, full_matrices=False)
                normal = vh[-1]
                rms = float(np.sqrt(np.mean((centered @ normal) ** 2)))
                if rms > 0.25:
                    continue
            except Exception:
                pass
        filtered.append(ring)
    return filtered


def ring_geometry(mol: Molecule, ring: Sequence[int]) -> tuple[np.ndarray, np.ndarray]:
    pos = atom_positions(mol)
    pts = pos[np.asarray(list(ring), dtype=np.int64)]
    centroid = pts.mean(axis=0)
    centered = pts - centroid[None, :]
    try:
        _, _, vh = np.linalg.svd(centered, full_matrices=False)
        normal = vh[-1]
    except Exception:
        normal = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    n = float(np.linalg.norm(normal))
    if n < 1.0e-12:
        normal = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    else:
        normal = normal / n
    return centroid, normal


def detect_pi_pi(mol: Molecule, max_results: int = 500, *, criteria=None, options=None) -> List[Dict[str, Any]]:
    from molecule_editor.crystal.figure_geometry import least_squares_plane

    limits = default_contact_criteria(criteria)["pi_pi"]
    evidence = {**limits, "ring_selection": "bond_graph_5_6_cycle_and_planarity", "aromaticity": "unassigned",
                "max_ring_rms_deviation": 0.25, "excluded": ["overlapping_rings", "undefined_plane", "locally_exclusive_disorder"]}
    rings = find_small_rings(mol)
    if len(rings) < 2:
        return []
    comps = component_ids(mol)
    geoms = [least_squares_plane([mol.atoms[index].pos() for index in ring]) for ring in rings]
    results: List[Dict[str, Any]] = []
    for pair_index, (i, j) in enumerate(combinations(range(len(rings)), 2)):
        if pair_index % 128 == 0:
            check_parser_cancelled(options, phase="crystal_pi_candidates")
        # Skip identical or heavily overlapping rings.
        if set(rings[i]) & set(rings[j]):
            continue
        if geoms[i]["normal"] is None or geoms[j]["normal"] is None or _locally_exclusive_contact(mol, [*rings[i], *rings[j]]):
            continue
        ci, ni = np.asarray(geoms[i]["centroid"]), np.asarray(geoms[i]["normal"])
        cj, nj = np.asarray(geoms[j]["centroid"]), np.asarray(geoms[j]["normal"])
        dist = float(np.linalg.norm(ci - cj))
        if dist > limits["max_centroid_distance"] or dist < limits["min_centroid_distance"]:
            continue
        plane_angle = degrees(np.arccos(np.clip(abs(float(np.dot(ni, nj))), -1.0, 1.0)))
        if plane_angle > limits["max_plane_angle"]:
            continue
        normal_sep = abs(float(np.dot(cj - ci, ni)))
        slippage = sqrt(max(dist * dist - normal_sep * normal_sep, 0.0))
        if normal_sep <= limits["max_normal_distance"] and slippage <= limits["max_slip"]:
            results.append({
                "type": "pi_pi",
                "label": f"π–π ring {i+1}···{j+1}: centroid={dist:.2f} Å, angle={plane_angle:.1f}°, slip={slippage:.2f} Å",
                "rings": (rings[i], rings[j]),
                "points": (ci.tolist(), cj.tolist()),
                "distance": dist,
                "angle": plane_angle,
                "slippage": slippage,
                "intermolecular": comps[rings[i][0]] != comps[rings[j][0]],
                "normal_component": normal_sep,
                "source": "geometry_candidate", "status": "candidate", "criteria": dict(evidence),
            })
            if len(results) >= max_results:
                return results
    return results


def detect_ch_pi(mol: Molecule, max_results: int = 500) -> List[Dict[str, Any]]:
    rings = find_small_rings(mol)
    if not rings:
        return []
    pos = atom_positions(mol)
    adj = bond_adjacency(mol)
    geoms = [ring_geometry(mol, r) for r in rings]
    results: List[Dict[str, Any]] = []
    for c_idx, atom in enumerate(mol.atoms):
        if atom.symbol != "C":
            continue
        for h_idx in [j for j in adj[c_idx] if mol.atoms[j].symbol == "H"]:
            for ridx, ring in enumerate(rings):
                if c_idx in ring or h_idx in ring:
                    continue
                centroid, normal = geoms[ridx]
                h_cent = float(np.linalg.norm(pos[h_idx] - centroid))
                if h_cent > 3.2:
                    continue
                angle = angle_degrees(pos[c_idx], pos[h_idx], centroid)
                if angle < 120.0:
                    continue
                # Require the H to approach either side of the ring plane.
                plane_dist = abs(float(np.dot(pos[h_idx] - centroid, normal)))
                if plane_dist > 3.0:
                    continue
                results.append({
                    "type": "ch_pi",
                    "label": f"C-H···π {c_idx+1}-{h_idx+1}···ring {ridx+1}: H···centroid={h_cent:.2f} Å, ∠={angle:.0f}°",
                    "atoms": (c_idx, h_idx),
                    "ring": ring,
                    "points": (pos[h_idx].tolist(), centroid.tolist()),
                    "distance": h_cent,
                    "angle": angle,
                })
                if len(results) >= max_results:
                    return results
    return results


def analyze_interactions(
    mol: Molecule,
    *,
    include_hbonds: bool = True,
    include_short_contacts: bool = True,
    include_halogen: bool = True,
    include_pi: bool = True,
    include_ch_pi: bool = True,
    options=None,
    criteria=None,
) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    detectors = [detector for enabled, detector in (
        (include_hbonds, detect_hydrogen_bonds), (include_short_contacts, detect_short_contacts),
        (include_halogen, detect_halogen_bonds), (include_pi, detect_pi_pi), (include_ch_pi, detect_ch_pi),
    ) if enabled]
    for index, detector in enumerate(detectors):
        check_parser_cancelled(options, phase="crystal_contact_search")
        report_parser_progress(options, "crystal_contact_search", current=index, total=len(detectors))
        if detector in (detect_halogen_bonds, detect_pi_pi):
            results.extend(detector(mol, criteria=criteria, options=options))
        elif options is not None and detector in (detect_hydrogen_bonds, detect_short_contacts):
            results.extend(detector(mol, options=options))
        else:
            results.extend(detector(mol))
    check_parser_cancelled(options, phase="crystal_contact_search")
    for item in results:
        item.setdefault("source", "geometry_candidate")
        item.setdefault("status", "candidate")
    return results


def interaction_summary_text(interactions: Sequence[Dict[str, Any]], max_lines: int = 500) -> str:
    counts: Dict[str, int] = defaultdict(int)
    for item in interactions:
        counts[str(item.get("type", "other"))] += 1
    label_map = {
        "hbond": "水素結合",
        "short_contact": "短接触",
        "halogen_bond": "ハロゲン結合",
        "pi_pi": "π–π",
        "ch_pi": "C-H···π",
        "custom_contact": "Custom contact",
    }
    lines = ["相互作用一覧", "=" * 32]
    if counts:
        lines.append("件数: " + ", ".join(f"{label_map.get(k, k)} {v}" for k, v in sorted(counts.items())))
    else:
        lines.append("検出された相互作用はありません。")
    lines.append("")
    for idx, item in enumerate(interactions[:max_lines], start=1):
        lines.append(f"{idx:4d}. {label_map.get(str(item.get('type')), str(item.get('type')))}  {item.get('label', '')}")
    if len(interactions) > max_lines:
        lines.append(f"... {len(interactions) - max_lines} 件省略")
    return "\n".join(lines)


def interaction_network_text(mol: Molecule, interactions: Sequence[Dict[str, Any]]) -> str:
    comps = component_ids(mol)
    comp_count = (max(comps) + 1) if comps else 0
    edges: set[tuple[int, int, str]] = set()
    for item in interactions:
        atoms = item.get("atoms") or ()
        if len(atoms) >= 2:
            atom_ids = [int(x) for x in atoms if 0 <= int(x) < len(comps)]
            if len(atom_ids) >= 2:
                c0 = comps[atom_ids[0]]
                for atom_id in atom_ids[1:]:
                    c1 = comps[atom_id]
                    if c0 != c1:
                        edges.add((min(c0, c1), max(c0, c1), str(item.get("type", "interaction"))))
    adj: Dict[int, set[int]] = defaultdict(set)
    for a, b, _kind in edges:
        adj[a].add(b)
        adj[b].add(a)
    visited: set[int] = set()
    nets: List[List[int]] = []
    for cid in range(comp_count):
        if cid in visited or cid not in adj:
            continue
        visited.add(cid)
        q: deque[int] = deque([cid])
        comp_net: List[int] = []
        while q:
            c = q.popleft()
            comp_net.append(c)
            for nb in adj[c]:
                if nb not in visited:
                    visited.add(nb)
                    q.append(nb)
        nets.append(sorted(comp_net))
    lines = ["相互作用ネットワーク（簡易）", "=" * 32]
    lines.append(f"分子成分数: {comp_count}")
    lines.append(f"分子間相互作用エッジ数: {len(edges)}")
    if not nets:
        lines.append("分子間ネットワークは検出されませんでした。")
    for i, net in enumerate(sorted(nets, key=len, reverse=True), start=1):
        lines.append(f"Network {i}: {len(net)} components -> " + ", ".join(str(x) for x in net[:80]))
    lines.append("")
    lines.append("Graph-setは完全な記号割当ではなく、相互作用グラフの簡易要約として表示しています。")
    return "\n".join(lines)


def powder_xrd_peaks(mol: Molecule, wavelength: float = 1.5406, two_theta_max: float = 60.0, max_index: int = 8) -> List[Dict[str, Any]]:
    """Approximate powder XRD peak list from the current crystal cell.

    Intensities use a simple atomic-number form factor and are intended for
    visual screening, not quantitative Rietveld analysis.
    """
    if not mol.metadata.get("crystal_view"):
        return []
    cell_md = mol.metadata.get("crystal_unit_cell") or {}
    matrix = np.asarray(cell_md.get("frac_to_cart") or [], dtype=np.float64)
    if matrix.shape != (3, 3):
        return []
    rec = np.linalg.inv(matrix).T  # reciprocal basis without 2π
    instances = mol.metadata.get("crystal_instances") or []
    frac = []
    z = []
    seen = set()
    for atom, rec_md in zip(mol.atoms, instances):
        try:
            f = np.asarray(rec_md.get("frac"), dtype=np.float64) % 1.0
        except Exception:
            continue
        key = (atom.symbol, tuple(np.round(f, 4)))
        if key in seen:
            continue
        seen.add(key)
        frac.append(f)
        z.append(atomic_number(atom.symbol) or 6)
    if not frac:
        return []
    frac_arr = np.asarray(frac, dtype=np.float64)
    z_arr = np.asarray(z, dtype=np.float64)
    peaks: List[Dict[str, Any]] = []
    lam = float(wavelength)
    for h in range(0, max_index + 1):
        for k in range(-max_index, max_index + 1):
            for l in range(-max_index, max_index + 1):
                if h == k == l == 0:
                    continue
                gvec = h * rec[0] + k * rec[1] + l * rec[2]
                gnorm = float(np.linalg.norm(gvec))
                if gnorm < 1.0e-12:
                    continue
                d = 1.0 / gnorm
                arg = lam / (2.0 * d)
                if not (0.0 < arg < 1.0):
                    continue
                two_theta = 2.0 * degrees(asin(arg))
                if two_theta > two_theta_max:
                    continue
                phase = np.exp(2j * np.pi * (frac_arr @ np.array([h, k, l], dtype=np.float64)))
                inten = float(abs(np.sum(z_arr * phase)) ** 2)
                if inten <= 1.0e-8:
                    continue
                peaks.append({"hkl": (h, k, l), "d": d, "two_theta": two_theta, "intensity": inten})
    # Merge nearly coincident peaks.
    peaks.sort(key=lambda x: float(x["two_theta"]))
    merged: List[Dict[str, Any]] = []
    for p in peaks:
        if merged and abs(float(merged[-1]["two_theta"]) - float(p["two_theta"])) < 0.03:
            merged[-1]["intensity"] = float(merged[-1]["intensity"]) + float(p["intensity"])
            merged[-1]["hkl"] = (str(merged[-1]["hkl"]) + "," + str(p["hkl"]))
        else:
            merged.append(dict(p))
    if merged:
        max_i = max(float(p["intensity"]) for p in merged) or 1.0
        for p in merged:
            p["relative_intensity"] = 100.0 * float(p["intensity"]) / max_i
    return merged[:300]


def powder_xrd_text(mol: Molecule) -> str:
    peaks = powder_xrd_peaks(mol)
    lines = ["粉末XRDシミュレーション（簡易）", "=" * 36, "Cu Kα λ=1.5406 Å, 相対強度は簡易原子番号重み", ""]
    lines.append(f"{'2θ / deg':>10}  {'d / Å':>10}  {'I/Imax':>8}  hkl")
    for p in peaks:
        lines.append(f"{float(p['two_theta']):10.3f}  {float(p['d']):10.4f}  {float(p.get('relative_intensity', 0.0)):8.1f}  {p['hkl']}")
    if not peaks:
        lines.append("ピークを計算できませんでした。")
    return "\n".join(lines)


def kabsch_transform(reference: np.ndarray, mobile: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    ref = np.asarray(reference, dtype=np.float64)
    mob = np.asarray(mobile, dtype=np.float64)
    if ref.shape != mob.shape or ref.ndim != 2 or ref.shape[1] != 3 or ref.shape[0] < 3:
        raise ValueError("重ね合わせには対応する3点以上の座標が必要です。")
    cref = ref.mean(axis=0)
    cmob = mob.mean(axis=0)
    x = mob - cmob
    y = ref - cref
    h = x.T @ y
    u, _s, vt = np.linalg.svd(h)
    r = vt.T @ u.T
    if np.linalg.det(r) < 0:
        vt[-1, :] *= -1.0
        r = vt.T @ u.T
    t = cref - cmob @ r
    aligned = mob @ r + t
    rmsd = float(np.sqrt(np.mean(np.sum((aligned - ref) ** 2, axis=1))))
    return r, t, rmsd


def _legacy_make_overlay_molecule(reference: Molecule, mobile: Molecule, n_match: Optional[int] = None) -> tuple[Molecule, float]:
    ref_heavy = [i for i, a in enumerate(reference.atoms) if a.symbol != "H"]
    mob_heavy = [i for i, a in enumerate(mobile.atoms) if a.symbol != "H"]
    n = min(len(ref_heavy), len(mob_heavy))
    if n_match is not None:
        n = min(n, max(0, int(n_match)))
    if n < 3:
        n = min(len(reference.atoms), len(mobile.atoms))
        ref_ids = list(range(n))
        mob_ids = list(range(n))
    else:
        ref_ids = ref_heavy[:n]
        mob_ids = mob_heavy[:n]
    if n < 3:
        raise ValueError("重ね合わせには少なくとも3原子が必要です。")
    ref_pos = np.asarray([reference.atoms[i].pos() for i in ref_ids], dtype=np.float64)
    mob_pos = np.asarray([mobile.atoms[i].pos() for i in mob_ids], dtype=np.float64)
    r, t, rmsd = kabsch_transform(ref_pos, mob_pos)
    atoms: List[Atom] = []
    colors: List[tuple[int, int, int]] = []
    for a in reference.atoms:
        atoms.append(Atom(a.symbol, a.x, a.y, a.z, a.charge))
        colors.append((55, 115, 220))
    offset = len(atoms)
    for a in mobile.atoms:
        p = np.asarray(a.pos(), dtype=np.float64) @ r + t
        atoms.append(Atom(a.symbol, float(p[0]), float(p[1]), float(p[2]), a.charge))
        colors.append((230, 85, 55))
    bonds = [Bond(b.i, b.j, b.order) for b in reference.bonds]
    bonds.extend(Bond(offset + b.i, offset + b.j, b.order) for b in mobile.bonds)
    mol = Molecule(
        name=f"Overlay: {reference.name} + {mobile.name}",
        path="",
        atoms=atoms,
        bonds=bonds,
        source_format="overlay",
        comment=f"overlay RMSD={rmsd:.4f} Å; reference={reference.name}; mobile={mobile.name}",
        read_only=False,
        modified=True,
        metadata={
            "overlay_view": True,
            "overlay_document": True,
            "overlay_reference_atoms": len(reference.atoms),
            "overlay_mobile_atoms": len(mobile.atoms),
            "overlay_rmsd": rmsd,
            "atom_colors_u8": colors,
        },
    )
    annotate_document_kind(mol, DocumentKind.OVERLAY)
    return mol, rmsd


def _element_matches(symbol: str, pattern: str) -> bool:
    pat = str(pattern or "*").strip()
    return pat in {"", "*", "Any", "any", "任意"} or str(symbol) == pat


def detect_custom_contacts(
    mol: Molecule,
    *,
    element1: str = "*",
    element2: str = "*",
    min_distance: float = 0.0,
    max_distance: float = 4.0,
    include_intramolecular: bool = False,
    exclude_bonded: bool = True,
    max_results: int = 3000,
) -> List[Dict[str, Any]]:
    """Detect user-defined element-pair contacts in the current display scene.

    This is display-layer analysis: it does not alter the source CIF or molecule.
    It is intentionally permissive so users can reproduce Mercury-like custom
    contact searches such as Cl...O 2.0-4.0 Å or O...H contacts.
    """
    if len(mol.atoms) < 2:
        return []
    lo = max(0.0, float(min_distance))
    hi = max(lo, float(max_distance))
    pos = atom_positions(mol)
    comps = component_ids(mol)
    bonded = bond_pairs(mol) if exclude_bonded else set()
    candidates1 = [i for i, atom in enumerate(mol.atoms) if _element_matches(atom.symbol, element1)]
    candidates2 = [i for i, atom in enumerate(mol.atoms) if _element_matches(atom.symbol, element2)]
    if not candidates1 or not candidates2:
        return []
    tree2 = _ckdtree(pos[np.asarray(candidates2, dtype=np.int64)])
    same_query = set(candidates1) == set(candidates2) and str(element1).strip() == str(element2).strip()
    results: List[Dict[str, Any]] = []
    seen: set[tuple[int, int]] = set()
    for i in candidates1:
        near = tree2.query_ball_point(pos[i], r=hi)
        for local_j in near:
            j = int(candidates2[int(local_j)])
            if i == j:
                continue
            key = (min(i, j), max(i, j))
            if key in seen:
                continue
            if same_query and j < i:
                continue
            if exclude_bonded and key in bonded:
                continue
            if not include_intramolecular and comps[i] == comps[j]:
                continue
            d = float(np.linalg.norm(pos[i] - pos[j]))
            if lo <= d <= hi:
                seen.add(key)
                results.append({
                    "type": "custom_contact",
                    "label": f"{mol.atoms[i].symbol}{i+1}···{mol.atoms[j].symbol}{j+1}: {d:.3f} Å",
                    "atoms": (i, j),
                    "line": (i, j),
                    "distance": d,
                    "intermolecular": comps[i] != comps[j],
                    "criteria": {
                        "element1": element1,
                        "element2": element2,
                        "min_distance": lo,
                        "max_distance": hi,
                        "include_intramolecular": bool(include_intramolecular),
                        "exclude_bonded": bool(exclude_bonded),
                    },
                })
                if len(results) >= max_results:
                    return results
    return results


def graph_set_like_text(mol: Molecule, interactions: Sequence[Dict[str, Any]]) -> str:
    """Return a conservative graph-set-style network summary.

    This is not a full crystallographic graph-set assignment.  It reports
    repeated ring/chain candidates in the intermolecular interaction graph and
    marks the output as a preliminary guide, which is safer than presenting an
    exact R/S/C/D graph-set symbol without full symmetry-path enumeration.
    """
    comps = component_ids(mol)
    edges: Dict[tuple[int, int], set[str]] = defaultdict(set)
    for item in interactions:
        atoms = item.get("atoms") or ()
        atom_ids = [int(x) for x in atoms if 0 <= int(x) < len(comps)]
        if len(atom_ids) < 2 and item.get("rings"):
            try:
                r0, r1 = item.get("rings")
                atom_ids = [int(r0[0]), int(r1[0])]
            except Exception:
                atom_ids = []
        if len(atom_ids) < 2:
            continue
        c0 = comps[atom_ids[0]]
        for atom_id in atom_ids[1:]:
            c1 = comps[atom_id]
            if c0 != c1:
                edges[(min(c0, c1), max(c0, c1))].add(str(item.get("type", "interaction")))
    adj: Dict[int, set[int]] = defaultdict(set)
    for a, b in edges:
        adj[a].add(b)
        adj[b].add(a)
    lines = ["Graph-set / ネットワーク要約（暫定）", "=" * 40]
    lines.append("注: 完全なGraph-set記号割当ではなく、表示中packing内の相互作用グラフからの暫定要約です。")
    lines.append(f"分子間エッジ: {len(edges)}")
    degrees = [len(adj[k]) for k in sorted(adj)]
    if degrees:
        lines.append(f"接続分子数: {len(degrees)}, 最大次数: {max(degrees)}, 平均次数: {sum(degrees)/len(degrees):.2f}")
    chain_like = sum(1 for d in degrees if d == 2)
    branch_like = sum(1 for d in degrees if d >= 3)
    end_like = sum(1 for d in degrees if d == 1)
    lines.append(f"端点候補: {end_like}, chain候補ノード: {chain_like}, branch/network候補ノード: {branch_like}")
    # Small cycle detection in the component graph, limited for responsiveness.
    cycles: set[tuple[int, ...]] = set()
    nodes = sorted(adj)[:200]
    for start in nodes:
        stack: list[tuple[int, list[int]]] = [(start, [start])]
        while stack and len(cycles) < 80:
            current, path = stack.pop()
            if len(path) > 8:
                continue
            for nb in sorted(adj[current]):
                if nb == start and len(path) >= 3:
                    cyc = tuple(sorted(path))
                    cycles.add(cyc)
                elif nb > start and nb not in path:
                    stack.append((nb, path + [nb]))
    if cycles:
        size_counts: Dict[int, int] = defaultdict(int)
        for cyc in cycles:
            size_counts[len(cyc)] += 1
        lines.append("環状モチーフ候補: " + ", ".join(f"{n}分子環 x {c}" for n, c in sorted(size_counts.items())))
    else:
        lines.append("表示範囲内で明確な環状ネットワーク候補は検出されませんでした。")
    kind_counts: Dict[str, int] = defaultdict(int)
    for kinds in edges.values():
        for kind in kinds:
            kind_counts[kind] += 1
    if kind_counts:
        label_map = {"hbond": "水素結合", "short_contact": "短接触", "halogen_bond": "ハロゲン結合", "pi_pi": "π–π", "ch_pi": "C-H···π", "custom_contact": "Custom"}
        lines.append("相互作用種: " + ", ".join(f"{label_map.get(k, k)} {v}" for k, v in sorted(kind_counts.items())))
    return "\n".join(lines)
