from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Atom, Bond, Molecule, normalize_bond_order


OVERLAY_LAYERS_KEY = "overlay_layers"
OVERLAY_PAIR_RESULTS_KEY = "overlay_pair_results"
OVERLAY_DIFFERENCE_VECTORS_KEY = "overlay_difference_vectors"

_DEFAULT_LAYER_COLORS: list[tuple[int, int, int]] = [
    (55, 115, 220),
    (230, 85, 55),
    (80, 170, 90),
    (180, 105, 220),
    (230, 160, 55),
    (70, 190, 210),
    (140, 140, 140),
    (225, 105, 160),
]


@dataclass(frozen=True)
class OverlayCorrespondence:
    reference_layer: int
    mobile_layer: int
    reference_atoms: list[int]
    mobile_atoms: list[int]


def _as_vec3(value: Sequence[float]) -> np.ndarray:
    return np.asarray([float(value[0]), float(value[1]), float(value[2])], dtype=np.float64)


def _identity_transform() -> list[list[float]]:
    return np.eye(3, dtype=np.float64).tolist()


def _zero_translation() -> list[float]:
    return [0.0, 0.0, 0.0]


def _valid_color(color: Sequence[int] | Sequence[float] | None, fallback: tuple[int, int, int]) -> list[int]:
    if color is None:
        return list(fallback)
    try:
        vals = [int(round(float(c))) for c in color[:3]]  # type: ignore[index]
        return [max(0, min(255, v)) for v in vals]
    except Exception:
        return list(fallback)


def _blend_color_with_white(color: Sequence[int], opacity: float) -> tuple[int, int, int]:
    """Approximate layer transparency in the single-molecule rendering path.

    The current renderer stores one direct RGB color per atom.  True per-layer
    actor opacity will be added when overlay documents are migrated to fully
    separate VTK layers.  Until then, blending toward white gives a stable,
    publication-friendly visual cue without touching the existing atom renderer.
    """

    alpha = max(0.05, min(1.0, float(opacity)))
    return tuple(int(round(alpha * int(c) + (1.0 - alpha) * 255)) for c in color[:3])


def molecule_to_overlay_layer(
    mol: Molecule,
    *,
    name: Optional[str] = None,
    color: Sequence[int] | None = None,
    opacity: float = 1.0,
    visible: bool = True,
) -> dict[str, Any]:
    fallback = _DEFAULT_LAYER_COLORS[0]
    atoms = [(a.symbol, float(a.x), float(a.y), float(a.z), float(a.charge)) for a in mol.atoms]
    bonds = [(int(b.i), int(b.j), int(normalize_bond_order(b.order))) for b in mol.bonds]
    return {
        "name": name or mol.name or "structure",
        "source_name": mol.name,
        "source_path": mol.path,
        "source_format": mol.source_format,
        "visible": bool(visible),
        "color": _valid_color(color, fallback),
        "opacity": max(0.05, min(1.0, float(opacity))),
        "transform": _identity_transform(),
        "translation": _zero_translation(),
        "atoms": atoms,
        "bonds": bonds,
        "atom_count": len(atoms),
        "bond_count": len(bonds),
    }


def _layer_positions(layer: dict[str, Any], transformed: bool = True) -> np.ndarray:
    atoms = layer.get("atoms") or []
    coords = np.asarray([[float(a[1]), float(a[2]), float(a[3])] for a in atoms], dtype=np.float64)
    if not transformed or coords.size == 0:
        return coords.reshape((-1, 3))
    rot = np.asarray(layer.get("transform") or np.eye(3), dtype=np.float64).reshape((3, 3))
    trans = np.asarray(layer.get("translation") or [0.0, 0.0, 0.0], dtype=np.float64).reshape((3,))
    return coords @ rot + trans


def _set_layer_transform(layer: dict[str, Any], rotation: np.ndarray, translation: np.ndarray) -> None:
    layer["transform"] = np.asarray(rotation, dtype=np.float64).reshape((3, 3)).tolist()
    layer["translation"] = np.asarray(translation, dtype=np.float64).reshape((3,)).tolist()


def kabsch_transform(reference: np.ndarray, mobile: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    ref = np.asarray(reference, dtype=np.float64).reshape((-1, 3))
    mob = np.asarray(mobile, dtype=np.float64).reshape((-1, 3))
    if len(ref) != len(mob) or len(ref) < 3:
        raise ValueError("重ね合わせには同数の対応原子が3個以上必要です。")
    cref = np.mean(ref, axis=0)
    cmob = np.mean(mob, axis=0)
    x = mob - cmob
    y = ref - cref
    h = x.T @ y
    u, _s, vt = np.linalg.svd(h)
    # Coordinates in Molevia are row vectors and are transformed as ``X @ R + t``.
    # For H = X.T @ Y the corresponding Kabsch rotation is U @ V.T.
    r = u @ vt
    if np.linalg.det(r) < 0:
        u[:, -1] *= -1.0
        r = u @ vt
    t = cref - cmob @ r
    aligned = mob @ r + t
    rmsd = float(np.sqrt(np.mean(np.sum((aligned - ref) ** 2, axis=1))))
    return r, t, rmsd


def _default_atom_match(reference: Molecule, mobile: Molecule, n_match: Optional[int] = None) -> tuple[list[int], list[int]]:
    ref_heavy = [i for i, a in enumerate(reference.atoms) if a.symbol != "H"]
    mob_heavy = [i for i, a in enumerate(mobile.atoms) if a.symbol != "H"]
    n = min(len(ref_heavy), len(mob_heavy))
    if n_match is not None:
        n = min(n, max(0, int(n_match)))
    if n >= 3:
        return ref_heavy[:n], mob_heavy[:n]
    n = min(len(reference.atoms), len(mobile.atoms))
    if n_match is not None:
        n = min(n, max(0, int(n_match)))
    return list(range(n)), list(range(n))


def _parse_atom_index_list(text: str, atom_count: int) -> list[int]:
    """Parse 1-based atom indices/ranges such as '1 2 5-8'."""
    indices: list[int] = []
    seen: set[int] = set()
    cleaned = text.replace(",", " ").replace(";", " ")
    for token in cleaned.split():
        if "-" in token:
            start_s, end_s = token.split("-", 1)
            start = int(start_s)
            end = int(end_s)
            step = 1 if end >= start else -1
            raw_values = range(start, end + step, step)
        else:
            raw_values = [int(token)]
        for raw in raw_values:
            idx = raw - 1
            if not (0 <= idx < atom_count):
                raise ValueError(f"原子番号 {raw} は範囲外です。")
            if idx not in seen:
                seen.add(idx)
                indices.append(idx)
    return indices


def parse_correspondence_text(reference_text: str, mobile_text: str, reference_count: int, mobile_count: int) -> tuple[list[int], list[int]]:
    ref = _parse_atom_index_list(reference_text, reference_count)
    mob = _parse_atom_index_list(mobile_text, mobile_count)
    if len(ref) != len(mob):
        raise ValueError("参照側と移動側の対応原子数が一致していません。")
    if len(ref) < 3:
        raise ValueError("重ね合わせには対応原子が3個以上必要です。")
    return ref, mob




@dataclass(frozen=True)
class OverlayCorrespondenceValidation:
    """Validation result for an ordered manual atom correspondence."""

    reference_atoms: tuple[int, ...]
    mobile_atoms: tuple[int, ...]
    errors: tuple[str, ...]
    warnings: tuple[str, ...]

    @property
    def valid(self) -> bool:
        return not self.errors


def _nearly_collinear_positions(mol: Molecule, indices: Sequence[int]) -> bool:
    if len(indices) < 3:
        return False
    coords = np.asarray([mol.atoms[int(i)].pos() for i in indices], dtype=np.float64)
    coords = coords - np.mean(coords, axis=0)
    try:
        singular = np.linalg.svd(coords, compute_uv=False)
    except np.linalg.LinAlgError:
        return True
    if singular.size < 2 or float(singular[0]) <= 1.0e-12:
        return True
    return float(singular[1]) <= max(1.0e-8, float(singular[0]) * 1.0e-5)


def validate_overlay_correspondence(
    reference: Molecule,
    mobile: Molecule,
    reference_atoms: Sequence[int],
    mobile_atoms: Sequence[int],
) -> OverlayCorrespondenceValidation:
    """Validate ordered zero-based atom correspondences used for Kabsch alignment.

    Hard errors block alignment.  Element mismatches and nearly-collinear point
    sets are warnings because a deliberate expert mapping can still be useful.
    """

    ref_ids = tuple(int(i) for i in reference_atoms)
    mob_ids = tuple(int(i) for i in mobile_atoms)
    errors: list[str] = []
    warnings: list[str] = []

    if len(ref_ids) != len(mob_ids):
        errors.append("参照側と移動側の対応原子数が一致していません。")
    if min(len(ref_ids), len(mob_ids)) < 3:
        errors.append("重ね合わせには対応原子が3個以上必要です。")
    if len(set(ref_ids)) != len(ref_ids):
        errors.append("参照側の対応原子に重複があります。")
    if len(set(mob_ids)) != len(mob_ids):
        errors.append("移動側の対応原子に重複があります。")

    if any(i < 0 or i >= len(reference.atoms) for i in ref_ids):
        errors.append("参照側に範囲外の原子番号があります。")
    if any(i < 0 or i >= len(mobile.atoms) for i in mob_ids):
        errors.append("移動側に範囲外の原子番号があります。")

    if not errors and len(ref_ids) == len(mob_ids):
        mismatches = [
            row + 1
            for row, (ri, mi) in enumerate(zip(ref_ids, mob_ids))
            if reference.atoms[ri].symbol != mobile.atoms[mi].symbol
        ]
        if mismatches:
            shown = ", ".join(str(i) for i in mismatches[:8])
            suffix = "…" if len(mismatches) > 8 else ""
            warnings.append(f"対応元素が一致しない行があります: {shown}{suffix}")
        if _nearly_collinear_positions(reference, ref_ids):
            warnings.append("参照側の対応原子がほぼ一直線上にあり、回転の決定が不安定になる可能性があります。")
        if _nearly_collinear_positions(mobile, mob_ids):
            warnings.append("移動側の対応原子がほぼ一直線上にあり、回転の決定が不安定になる可能性があります。")

    return OverlayCorrespondenceValidation(ref_ids, mob_ids, tuple(errors), tuple(warnings))

def create_overlay_molecule(
    structures: Sequence[Molecule],
    *,
    align_to_first: bool = False,
    manual_pair: Optional[tuple[list[int], list[int]]] = None,
    opacity: float = 0.92,
) -> tuple[Molecule, list[dict[str, Any]]]:
    if len(structures) < 2:
        raise ValueError("複数構造表示には2個以上の構造が必要です。")
    layers: list[dict[str, Any]] = []
    pair_results: list[dict[str, Any]] = []
    reference = structures[0]
    for idx, mol in enumerate(structures):
        layer = molecule_to_overlay_layer(
            mol,
            name=mol.name or f"structure {idx + 1}",
            color=_DEFAULT_LAYER_COLORS[idx % len(_DEFAULT_LAYER_COLORS)],
            opacity=1.0 if idx == 0 else opacity,
            visible=True,
        )
        if idx > 0 and align_to_first:
            correspondence_warnings: list[str] = []
            if idx == 1 and manual_pair is not None:
                ref_ids, mob_ids = manual_pair
                validation = validate_overlay_correspondence(reference, mol, ref_ids, mob_ids)
                if not validation.valid:
                    raise ValueError(" / ".join(validation.errors))
                ref_ids = list(validation.reference_atoms)
                mob_ids = list(validation.mobile_atoms)
                correspondence_warnings = list(validation.warnings)
            else:
                ref_ids, mob_ids = _default_atom_match(reference, mol)
            if len(ref_ids) < 3 or len(mob_ids) < 3:
                raise ValueError("重ね合わせには3原子以上の対応が必要です。")
            ref_pos = np.asarray([reference.atoms[i].pos() for i in ref_ids], dtype=np.float64)
            mob_pos = np.asarray([mol.atoms[i].pos() for i in mob_ids], dtype=np.float64)
            r, t, rmsd = kabsch_transform(ref_pos, mob_pos)
            _set_layer_transform(layer, r, t)
            pair_results.append(
                {
                    "reference_layer": 0,
                    "mobile_layer": idx,
                    "reference_name": reference.name,
                    "mobile_name": mol.name,
                    "rmsd": rmsd,
                    "matched_atoms": len(ref_ids),
                    "reference_atoms": list(ref_ids),
                    "mobile_atoms": list(mob_ids),
                    "correspondence_warnings": correspondence_warnings,
                }
            )
        layers.append(layer)

    overlay = Molecule(
        name="Overlay: " + " + ".join(m.name for m in structures[:4]) + (" ..." if len(structures) > 4 else ""),
        path="",
        atoms=[],
        bonds=[],
        source_format="overlay",
        comment="multi-structure overlay",
        read_only=True,
        modified=True,
        metadata={
            "overlay_view": True,
            "overlay_document": True,
            OVERLAY_LAYERS_KEY: layers,
            OVERLAY_PAIR_RESULTS_KEY: pair_results,
            "overlay_structure_names": [m.name for m in structures],
        },
    )
    annotate_document_kind(overlay, DocumentKind.OVERLAY)
    rebuild_overlay_molecule(overlay)
    return overlay, pair_results


def make_pair_overlay_molecule(
    reference: Molecule,
    mobile: Molecule,
    *,
    align: bool = True,
    reference_atoms: Optional[list[int]] = None,
    mobile_atoms: Optional[list[int]] = None,
    n_match: Optional[int] = None,
) -> tuple[Molecule, float]:
    manual_pair = None
    if reference_atoms is not None and mobile_atoms is not None:
        manual_pair = (list(reference_atoms), list(mobile_atoms))
    elif n_match is not None:
        ref, mob = _default_atom_match(reference, mobile, n_match=n_match)
        manual_pair = (ref, mob)
    overlay, results = create_overlay_molecule([reference, mobile], align_to_first=align, manual_pair=manual_pair)
    rmsd = float(results[0]["rmsd"]) if results else float("nan")
    return overlay, rmsd


def rebuild_overlay_molecule(mol: Molecule) -> Molecule:
    layers = mol.metadata.get(OVERLAY_LAYERS_KEY) or []
    atoms: list[Atom] = []
    bonds: list[Bond] = []
    colors: list[tuple[int, int, int]] = []
    display_layers: list[int] = []
    atom_source_indices: list[int] = []
    display_atom_ranges: list[dict[str, Any]] = []

    for layer_index, layer in enumerate(layers):
        if not bool(layer.get("visible", True)):
            continue
        start = len(atoms)
        color = _valid_color(layer.get("color"), _DEFAULT_LAYER_COLORS[layer_index % len(_DEFAULT_LAYER_COLORS)])
        opacity = float(layer.get("opacity", 1.0))
        display_color = _blend_color_with_white(color, opacity)
        coords = _layer_positions(layer, transformed=True)
        raw_atoms = layer.get("atoms") or []
        for atom_index, raw in enumerate(raw_atoms):
            p = coords[atom_index]
            charge = float(raw[4]) if len(raw) > 4 else 0.0
            atoms.append(Atom(str(raw[0]), float(p[0]), float(p[1]), float(p[2]), charge))
            colors.append(display_color)
            display_layers.append(layer_index)
            atom_source_indices.append(atom_index)
        for raw_bond in layer.get("bonds") or []:
            try:
                i, j, order = int(raw_bond[0]), int(raw_bond[1]), normalize_bond_order(raw_bond[2])
            except Exception:
                continue
            if 0 <= i < len(raw_atoms) and 0 <= j < len(raw_atoms):
                bonds.append(Bond(start + i, start + j, order))
        display_atom_ranges.append(
            {
                "layer_index": layer_index,
                "name": layer.get("name", f"structure {layer_index + 1}"),
                "start": start,
                "count": len(raw_atoms),
                "visible": True,
            }
        )

    mol.atoms = atoms
    mol.bonds = bonds
    mol.metadata["atom_colors_u8"] = colors
    mol.metadata["overlay_display_atom_layers"] = display_layers
    mol.metadata["overlay_display_atom_source_indices"] = atom_source_indices
    mol.metadata["overlay_display_atom_ranges"] = display_atom_ranges
    mol.metadata["overlay_layer_count"] = len(layers)
    mol.metadata["overlay_enabled_structure_count"] = len(display_atom_ranges)
    mol.metadata["overlay_structure_names"] = [str(layer.get("name", f"structure {i + 1}")) for i, layer in enumerate(layers)]
    mol.comment = overlay_report_text(mol, compact=True)
    mol.read_only = True
    annotate_document_kind(mol, DocumentKind.OVERLAY)
    return mol


def set_overlay_layer_visibility(mol: Molecule, layer_index: int, visible: bool) -> None:
    layers = mol.metadata.get(OVERLAY_LAYERS_KEY) or []
    if not (0 <= layer_index < len(layers)):
        raise IndexError("overlay layer index out of range")
    layers[layer_index]["visible"] = bool(visible)
    rebuild_overlay_molecule(mol)


def set_overlay_layer_style(mol: Molecule, layer_index: int, *, color: Optional[Sequence[int]] = None, opacity: Optional[float] = None) -> None:
    layers = mol.metadata.get(OVERLAY_LAYERS_KEY) or []
    if not (0 <= layer_index < len(layers)):
        raise IndexError("overlay layer index out of range")
    if color is not None:
        layers[layer_index]["color"] = _valid_color(color, _DEFAULT_LAYER_COLORS[layer_index % len(_DEFAULT_LAYER_COLORS)])
    if opacity is not None:
        layers[layer_index]["opacity"] = max(0.05, min(1.0, float(opacity)))
    rebuild_overlay_molecule(mol)


def translate_overlay_layer(mol: Molecule, layer_index: int, delta: Sequence[float]) -> None:
    layers = mol.metadata.get(OVERLAY_LAYERS_KEY) or []
    if not (0 <= layer_index < len(layers)):
        raise IndexError("overlay layer index out of range")
    layer = layers[layer_index]
    trans = np.asarray(layer.get("translation") or [0.0, 0.0, 0.0], dtype=np.float64)
    trans = trans + _as_vec3(delta)
    layer["translation"] = trans.tolist()
    rebuild_overlay_molecule(mol)


def apply_pair_alignment(
    mol: Molecule,
    reference_layer: int,
    mobile_layer: int,
    reference_atoms: Sequence[int],
    mobile_atoms: Sequence[int],
) -> float:
    layers = mol.metadata.get(OVERLAY_LAYERS_KEY) or []
    if not (0 <= reference_layer < len(layers) and 0 <= mobile_layer < len(layers)):
        raise IndexError("overlay layer index out of range")
    if len(reference_atoms) != len(mobile_atoms) or len(reference_atoms) < 3:
        raise ValueError("同数の対応原子が3個以上必要です。")
    ref_layer = layers[reference_layer]
    mob_layer = layers[mobile_layer]
    ref_raw = _layer_positions(ref_layer, transformed=True)
    # Fit from the mobile layer's original coordinates to the currently displayed
    # reference coordinates.  This preserves any existing transform on the reference layer.
    mob_raw = _layer_positions(mob_layer, transformed=False)
    ref_ids = [int(i) for i in reference_atoms]
    mob_ids = [int(i) for i in mobile_atoms]
    ref_pos = ref_raw[ref_ids]
    mob_pos = mob_raw[mob_ids]
    r, t, rmsd = kabsch_transform(ref_pos, mob_pos)
    _set_layer_transform(mob_layer, r, t)
    results = mol.metadata.setdefault(OVERLAY_PAIR_RESULTS_KEY, [])
    results.append(
        {
            "reference_layer": reference_layer,
            "mobile_layer": mobile_layer,
            "reference_name": ref_layer.get("name"),
            "mobile_name": mob_layer.get("name"),
            "rmsd": rmsd,
            "matched_atoms": len(ref_ids),
            "reference_atoms": ref_ids,
            "mobile_atoms": mob_ids,
        }
    )
    rebuild_overlay_molecule(mol)
    return rmsd


def overlay_difference_vectors(mol: Molecule, reference_layer: int = 0, mobile_layer: int = 1) -> list[tuple[int, tuple[float, float, float], float]]:
    layers = mol.metadata.get(OVERLAY_LAYERS_KEY) or []
    if not (0 <= reference_layer < len(layers) and 0 <= mobile_layer < len(layers)):
        return []
    ref_layer = layers[reference_layer]
    mob_layer = layers[mobile_layer]
    ref_pos = _layer_positions(ref_layer, transformed=True)
    mob_pos = _layer_positions(mob_layer, transformed=True)
    n = min(len(ref_pos), len(mob_pos))
    vectors: list[tuple[int, tuple[float, float, float], float]] = []
    for idx in range(n):
        vec = mob_pos[idx] - ref_pos[idx]
        length = float(np.linalg.norm(vec))
        vectors.append((idx, (float(vec[0]), float(vec[1]), float(vec[2])), length))
    return vectors


def overlay_force_vectors_for_display(mol: Molecule, reference_layer: int = 0, mobile_layer: int = 1) -> list[tuple[float, float, float]]:
    """Return vectors aligned to current display atoms for VTK force-arrow overlay."""
    vectors = [(0.0, 0.0, 0.0) for _ in mol.atoms]
    diff = overlay_difference_vectors(mol, reference_layer, mobile_layer)
    ranges = mol.metadata.get("overlay_display_atom_ranges") or []
    ref_range = next((r for r in ranges if int(r.get("layer_index", -1)) == reference_layer), None)
    if ref_range is None:
        return vectors
    start = int(ref_range.get("start", 0))
    count = int(ref_range.get("count", 0))
    for idx, vec, _length in diff:
        if idx < count and start + idx < len(vectors):
            vectors[start + idx] = vec
    return vectors


def overlay_rmsd_table(mol: Molecule) -> str:
    layers = mol.metadata.get(OVERLAY_LAYERS_KEY) or []
    if len(layers) < 2:
        return "重ね合わせ構造がありません。\n"
    lines = ["Overlay RMSD / difference summary", ""]
    results = mol.metadata.get(OVERLAY_PAIR_RESULTS_KEY) or []
    if results:
        lines.append("Recorded alignments:")
        for idx, item in enumerate(results, start=1):
            rmsd = item.get("rmsd")
            try:
                rmsd_text = f"{float(rmsd):.5f} Å"
            except Exception:
                rmsd_text = str(rmsd)
            lines.append(
                f"  {idx}. {item.get('reference_name', item.get('reference_layer'))} vs "
                f"{item.get('mobile_name', item.get('mobile_layer'))}: RMSD={rmsd_text}, "
                f"matched atoms={item.get('matched_atoms', '—')}"
            )
    else:
        lines.append("Recorded alignments: none")

    lines.append("")
    lines.append("Current layer pairs, first N atoms:")
    for i in range(len(layers)):
        for j in range(i + 1, len(layers)):
            p = overlay_difference_vectors(mol, i, j)
            if not p:
                continue
            lengths = np.asarray([x[2] for x in p], dtype=np.float64)
            lines.append(
                f"  {i + 1}:{layers[i].get('name')} vs {j + 1}:{layers[j].get('name')}  "
                f"N={len(lengths)}, RMSD={float(np.sqrt(np.mean(lengths * lengths))):.5f} Å, "
                f"mean={float(np.mean(lengths)):.5f} Å, max={float(np.max(lengths)):.5f} Å"
            )
    return "\n".join(lines) + "\n"


def overlay_report_text(mol: Molecule, compact: bool = False) -> str:
    layers = mol.metadata.get(OVERLAY_LAYERS_KEY) or []
    if not layers:
        return "OverlayDocument"
    if compact:
        shown = sum(1 for layer in layers if layer.get("visible", True))
        return f"OverlayDocument: {shown}/{len(layers)} structures visible"
    lines = ["OverlayDocument", ""]
    lines.append(f"Displayed atoms: {len(mol.atoms)}")
    lines.append(f"Displayed bonds: {len(mol.bonds)}")
    lines.append(f"Layers: {len(layers)}")
    for idx, layer in enumerate(layers, start=1):
        visible = "ON" if layer.get("visible", True) else "OFF"
        color = layer.get("color", [])
        opacity = float(layer.get("opacity", 1.0))
        atoms = layer.get("atom_count", len(layer.get("atoms") or []))
        bonds = layer.get("bond_count", len(layer.get("bonds") or []))
        lines.append(
            f"  {idx}. {layer.get('name', f'structure {idx}')}  "
            f"visible={visible}, atoms={atoms}, bonds={bonds}, color={color}, opacity={opacity:.2f}"
        )
    lines.append("")
    lines.append(overlay_rmsd_table(mol).rstrip())
    return "\n".join(lines) + "\n"


def clone_overlay_as_plain_molecule(mol: Molecule) -> Molecule:
    atoms = [Atom(a.symbol, a.x, a.y, a.z, a.charge) for a in mol.atoms]
    bonds = [Bond(b.i, b.j, b.order) for b in mol.bonds]
    out = Molecule(
        name=f"{mol.name}_extracted.xyz",
        path="",
        atoms=atoms,
        bonds=bonds,
        source_format="xyz",
        comment="extracted from overlay display",
        read_only=False,
        modified=True,
        metadata={},
    )
    return out


# Compatibility wrapper for older imports in crystal.analysis/main_window.
def make_overlay_molecule(reference: Molecule, mobile: Molecule, n_match: Optional[int] = None) -> tuple[Molecule, float]:
    return make_pair_overlay_molecule(reference, mobile, align=True, n_match=n_match)
