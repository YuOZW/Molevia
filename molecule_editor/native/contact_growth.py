from __future__ import annotations

from typing import Any, Sequence

import numpy as np

from molecule_editor.native import native_module, record_native_call


def grow_component_graph_native(
    component_ids: Sequence[int],
    interaction_pairs: Any,
    seed_atom_indices: Sequence[int],
    *,
    generations: int = 1,
) -> tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...], tuple[tuple[int, int], ...]] | None:
    """Grow component selection with the optional C++ contact kernel.

    Returns ``(seed_components, included_components, selected_atom_indices, edges)``
    or ``None`` when the native extension is unavailable or rejects the input.
    The Python caller remains responsible for extracting interaction atom pairs
    from rich dictionaries, preserving labels, and applying UI/report logic.
    """

    native = native_module()
    if native is None:
        record_native_call("grow_component_graph", "fallback")
        return None
    kernel = getattr(native, "grow_component_graph", None)
    if not callable(kernel):
        record_native_call("grow_component_graph", "fallback")
        return None
    comps = np.asarray(component_ids, dtype=np.int64).reshape((-1,))
    pairs = np.asarray(interaction_pairs, dtype=np.int64).reshape((-1, 2))
    seeds = np.asarray(seed_atom_indices, dtype=np.int64).reshape((-1,))
    try:
        seed_components, included, selected, edges = kernel(
            comps,
            pairs,
            seeds,
            int(generations),
        )
    except Exception:
        record_native_call("grow_component_graph", "error_fallback")
        return None
    record_native_call("grow_component_graph", "native")
    edge_arr = np.asarray(edges, dtype=np.int64).reshape((-1, 2))
    return (
        tuple(int(x) for x in np.asarray(seed_components, dtype=np.int64).reshape((-1,)).tolist()),
        tuple(int(x) for x in np.asarray(included, dtype=np.int64).reshape((-1,)).tolist()),
        tuple(int(x) for x in np.asarray(selected, dtype=np.int64).reshape((-1,)).tolist()),
        tuple((int(a), int(b)) for a, b in edge_arr.tolist()),
    )


__all__ = ["grow_component_graph_native"]
