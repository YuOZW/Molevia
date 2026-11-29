from __future__ import annotations

import copy
from typing import Any, Dict, Tuple

from molecule_editor.config.constants import CRYSTAL_VIEW_LABELS
from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Molecule
from molecule_editor.core.performance import perf_event, perf_span
from molecule_editor.crystal.cif_reader import CifLazyBlockRef
from molecule_editor.crystal.initial_display import build_initial_cif_display_molecule


# 1.1.142: cache the resolved display molecule template per lazy CIF block.
# ``CifLazyBlockRef`` already memoizes CrystalStructure construction; this cache
# avoids rebuilding the Molecule/atoms/bonds display object when another lazy
# placeholder points at the same block or when the tree rebuilds lightweight
# placeholders around an already materialized ref.
_DISPLAY_CACHE: Dict[Tuple[str, str, int, str, str, bool], Molecule] = {}


def cif_lazy_block_cache_key(ref: CifLazyBlockRef) -> Tuple[str, str, int, str, str]:
    """Return the stable cache key for one CIF lazy data block."""

    return (str(ref.path), str(ref.data_name or ""), int(ref.block_index), str(ref.loader or "fallback"), str(ref.metadata.get("cif_source_sha256") or ""))


def clear_lazy_cif_block_display_cache_for_tests() -> None:
    _DISPLAY_CACHE.clear()


def should_defer_lazy_cif_block_resolution(input_context: Any | None) -> bool:
    """Return True when a lazy CIF block must stay unresolved for this input.

    Key-repeat tree navigation is a continuous highlight-only gesture after
    1.1.141.  Resolving CIF blocks there materializes intermediate selections
    that the user may never view.  Final commit, mouse click, and Enter/Space
    selection are allowed to resolve the block.
    """

    if input_context is None:
        return False
    input_type = str(getattr(input_context, "input_type", "") or "")
    metadata = getattr(input_context, "metadata", {}) or {}
    input_category = str(getattr(input_context, "input_category", "") or metadata.get("input_category") or "")
    input_subtype = str(metadata.get("input_subtype") or "")
    if input_type == "tree_navigation_final_commit" or input_category == "commit_after_burst":
        return False
    if input_type == "tree_navigation":
        return True
    if input_category == "continuous" and "tree_key_repeat" in input_subtype:
        return True
    return False


def _lazy_block_summary(ref: CifLazyBlockRef) -> Dict[str, Any]:
    meta = dict(ref.metadata or {})
    cell = meta.get("cell") if isinstance(meta.get("cell"), dict) else {}
    return {
        "name": ref.data_name,
        "path": ref.path,
        "cell": dict(cell),
        "space_group_name": meta.get("space_group_name"),
        "space_group_number": meta.get("space_group_number"),
        "asymmetric_unit_atoms": int(meta.get("atom_count") or 0),
        "symmetry_operations": int(meta.get("symmetry_operation_count") or 0),
        "geom_bonds": int(meta.get("geom_bond_count") or 0),
        "geom_hbonds": int(meta.get("geom_hbond_count") or 0),
        "read_warnings": [],
        "metadata": {
            "data_block": ref.data_name,
            "data_block_index": int(ref.block_index),
            "data_block_count": int(ref.block_count),
            "formula_sum": meta.get("formula_sum", ""),
            "formula_moiety": meta.get("formula_moiety", ""),
            "cif_loader": ref.loader,
            "cif_lazy_block_placeholder": True,
        },
    }


def build_lazy_cif_block_placeholder(ref: CifLazyBlockRef, *, color_by_molecule: bool = False) -> Molecule:
    """Return a lightweight tree/display placeholder for an unselected CIF block."""
    label = CRYSTAL_VIEW_LABELS.get("asymmetric", "asymmetric")
    block_name = str(ref.data_name or f"data_{ref.block_index}")
    meta = dict(ref.metadata or {})
    metadata: Dict[str, Any] = {
        "tree_kind": "crystal",
        "crystal_view": True,
        "crystal_display_mode": "asymmetric",
        "crystal_display_label": label,
        "crystal_summary": _lazy_block_summary(ref),
        "crystal_lazy_placeholder": True,
        "cif_lazy_block_ref": ref,
        "cif_lazy_block_resolved": False,
        "cif_lazy_block_cache_key": cif_lazy_block_cache_key(ref),
        "cif_preferred_color_by_molecule": bool(color_by_molecule),
        "crystal_color_by_molecule": bool(color_by_molecule),
        "cif_lazy_block_source": "alpha_1.1.142",
        "cif_data_block_index": int(ref.block_index),
        "cif_data_block_count": int(ref.block_count),
        "cif_data_block_name": block_name,
        "cif_data_block_metadata": meta,
        "cif_lazy_payload": {
            "packing": True,
            "contacts": True,
            "void": True,
            "morphology": True,
            "publication": True,
            "crystal_structure": "on_select",
            "source": "alpha_1.1.142",
        },
    }
    mol = Molecule(
        name=f"{block_name} - {label} (lazy)",
        path=ref.path,
        atoms=[],
        bonds=[],
        source_format="cif",
        read_only=True,
        comment=f"{label} (lazy)",
        metadata=metadata,
    )
    annotate_document_kind(mol, DocumentKind.CRYSTAL)
    return mol


def is_lazy_cif_block_molecule(mol: Molecule | None) -> bool:
    if mol is None:
        return False
    return bool(getattr(mol, "metadata", {}).get("crystal_lazy_placeholder")) and not bool(
        getattr(mol, "metadata", {}).get("cif_lazy_block_resolved")
    )


def _copy_display_template(template: Molecule) -> Molecule:
    return copy.deepcopy(template)


def _display_cache_key(ref: CifLazyBlockRef, *, color_by_molecule: bool) -> tuple[str, str, int, str, str, bool]:
    return (*cif_lazy_block_cache_key(ref), bool(color_by_molecule))


def _resolved_template_for_ref(ref: CifLazyBlockRef, *, color_by_molecule: bool = False) -> tuple[Molecule, bool]:
    key = _display_cache_key(ref, color_by_molecule=color_by_molecule)
    cached = _DISPLAY_CACHE.get(key)
    if cached is not None:
        perf_event(
            "core.cif.lazy_block.display_cache_hit",
            path=str(ref.path),
            data_name=str(ref.data_name or ""),
            block_index=int(ref.block_index),
        )
        return _copy_display_template(cached), True
    with perf_span(
        "core.cif.resolve_lazy_block_molecule.build_display",
        path=str(ref.path),
        data_name=str(ref.data_name or ""),
        block_index=int(ref.block_index),
    ):
        crystal = ref.build_crystal()
        resolved = build_initial_cif_display_molecule(crystal, color_by_molecule=bool(color_by_molecule))
    _DISPLAY_CACHE[key] = _copy_display_template(resolved)
    return resolved, False


def _apply_resolved_template(mol: Molecule, resolved: Molecule, ref: CifLazyBlockRef, *, cache_hit: bool) -> None:
    preserve = {
        key: mol.metadata.get(key)
        for key in (
            "file_path",
            "view_center_key",
            "view_center_xyz",
            "tree_title_base",
            "cif_data_block_index",
            "cif_data_block_count",
            "cif_data_block_name",
            "cif_lazy_block_cache_key",
        )
        if key in mol.metadata
    }
    mol.name = resolved.name
    mol.path = resolved.path
    mol.atoms = resolved.atoms
    mol.bonds = resolved.bonds
    mol.cube = resolved.cube
    mol.source_format = resolved.source_format
    mol.comment = resolved.comment
    mol.read_only = resolved.read_only
    mol.modified = resolved.modified
    metadata = dict(resolved.metadata)
    metadata.update(preserve)
    metadata["crystal_lazy_placeholder"] = False
    metadata["cif_lazy_block_resolved"] = True
    metadata["cif_lazy_block_ref"] = ref
    metadata["cif_lazy_block_cache_key"] = cif_lazy_block_cache_key(ref)
    metadata["cif_lazy_block_cache_hit"] = bool(getattr(ref, "_crystal", None) is not None and cache_hit)
    metadata["cif_lazy_block_display_cache_hit"] = bool(cache_hit)
    metadata["cif_lazy_block_source"] = "alpha_1.1.142"
    metadata["cif_lazy_payload"] = {
        "packing": True,
        "contacts": True,
        "void": True,
        "morphology": True,
        "publication": True,
        "source": "alpha_1.1.142",
    }
    mol.metadata = metadata
    annotate_document_kind(mol, DocumentKind.CRYSTAL)


def resolve_lazy_cif_block_molecule(mol: Molecule) -> Molecule:
    """Materialize a lazy CIF block placeholder in place and return ``mol``."""
    if not is_lazy_cif_block_molecule(mol):
        return mol
    ref = mol.metadata.get("cif_lazy_block_ref")
    if not isinstance(ref, CifLazyBlockRef):
        return mol
    with perf_span(
        "core.cif.resolve_lazy_block_molecule",
        path=str(ref.path),
        data_name=str(ref.data_name or ""),
        block_index=int(ref.block_index),
    ):
        color_by_molecule = bool(
            mol.metadata.get(
                "cif_preferred_color_by_molecule",
                mol.metadata.get("crystal_color_by_molecule", False),
            )
        )
        resolved, cache_hit = _resolved_template_for_ref(ref, color_by_molecule=color_by_molecule)
        _apply_resolved_template(mol, resolved, ref, cache_hit=cache_hit)
        mol.metadata["cif_preferred_color_by_molecule"] = color_by_molecule
        mol.metadata["crystal_color_by_molecule"] = color_by_molecule
    return mol
