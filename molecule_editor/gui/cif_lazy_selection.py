from __future__ import annotations

from typing import Any

from molecule_editor.core.models import Molecule
from molecule_editor.core.performance import perf_event, perf_span
from molecule_editor.core.ux_responsiveness import (
    current_ux_input,
    ux_input_coalesced,
    ux_input_first_feedback,
    ux_input_state_commit,
    ux_input_update_metadata,
)
from molecule_editor.gui.message_boxes import safe_warning


def handle_lazy_cif_block_before_tree_display(parent: Any, mol: Molecule) -> bool:
    """Resolve or defer a lazy CIF block before tree-driven molecule display.

    Return True when the caller should stop the display path because the block
    was deferred or an error dialog was shown.  Return False when the molecule is
    already displayable, including the case where the lazy block was resolved.
    """

    if not bool(getattr(mol, "metadata", {}).get("crystal_lazy_placeholder")) or bool(
        mol.metadata.get("cif_lazy_block_resolved")
    ):
        return False
    input_context = current_ux_input()
    try:
        from molecule_editor.crystal.cif_lazy_display import (
            resolve_lazy_cif_block_molecule,
            should_defer_lazy_cif_block_resolution,
        )
    except Exception:
        resolve_lazy_cif_block_molecule = None  # type: ignore[assignment]
        should_defer_lazy_cif_block_resolution = lambda _context: False  # type: ignore[assignment]
    if should_defer_lazy_cif_block_resolution(input_context):
        perf_event(
            "gui.file_actions.display.resolve_lazy_cif_block.deferred_tree_navigation",
            block_index=mol.metadata.get("cif_data_block_index"),
            cache_key=str(mol.metadata.get("cif_lazy_block_cache_key") or ""),
            input_id=str(getattr(input_context, "input_id", "") or ""),
        )
        ux_input_coalesced(1, queue="cif_lazy_block_resolve", surface="tree_navigation_deferred_cif_lazy_block")
        return True
    with perf_span("gui.file_actions.display.resolve_lazy_cif_block", block_index=mol.metadata.get("cif_data_block_index")):
        try:
            ux_input_first_feedback(surface="cif_lazy_block_resolve_start", block_index=mol.metadata.get("cif_data_block_index"))
            if resolve_lazy_cif_block_molecule is None:
                raise RuntimeError("CIF lazy display resolver is unavailable")
            resolve_lazy_cif_block_molecule(mol)
            cache_hit = bool(mol.metadata.get("cif_lazy_block_display_cache_hit") or mol.metadata.get("cif_lazy_block_cache_hit"))
            active_context = current_ux_input()
            lazy_count = int(active_context.metadata.get("lazy_resolve_count") or 0) + 1 if active_context is not None else 1
            ux_input_update_metadata(lazy_resolve_count=lazy_count, cif_lazy_block_cache_hit=cache_hit)
            ux_input_state_commit(
                surface="cif_lazy_block_resolved",
                block_index=mol.metadata.get("cif_data_block_index"),
                cif_lazy_block_cache_hit=cache_hit,
            )
        except Exception as exc:
            safe_warning(parent, "CIF block読み込みエラー", f"{mol.name}\n\n{exc}")
            return True
    return False
