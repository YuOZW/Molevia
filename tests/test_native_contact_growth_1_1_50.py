from __future__ import annotations

import pytest

from molecule_editor.crystal.environment_service import grow_components_by_interactions, interaction_atom_pairs
from molecule_editor.native import call_stats, native_function_available, refresh_native_cache, reset_call_stats
from molecule_editor.native.contact_growth import grow_component_graph_native
from molecule_editor.native.kernels import NATIVE_KERNEL_GROUPS


def _component_ids() -> list[int]:
    return [0, 0, 1, 1, 2, 2, 3, 3]


def _interactions() -> list[dict[str, object]]:
    return [
        {"type": "short_contact", "atoms": (1, 2)},
        {"type": "hbond", "atoms": (3, 4)},
        {"type": "halogen", "atoms": (5, 6)},
        {"type": "ignored_intramolecular", "atoms": (0, 1)},
        {"type": "ignored_bad", "atoms": (99, 1)},
    ]


def test_kernel_registry_includes_contact_growth() -> None:
    assert "grow_component_graph" in NATIVE_KERNEL_GROUPS["crystal_contact"]


def test_interaction_atom_pairs_preserve_python_edge_semantics() -> None:
    assert interaction_atom_pairs(_component_ids(), _interactions()) == ((1, 2), (3, 4), (5, 6), (0, 1))


def test_contact_growth_fallback_when_native_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOLEVIA_DISABLE_NATIVE", "1")
    refresh_native_cache()
    reset_call_stats()
    try:
        result = grow_components_by_interactions(_component_ids(), _interactions(), [0], generations=2)
    finally:
        monkeypatch.delenv("MOLEVIA_DISABLE_NATIVE", raising=False)
        refresh_native_cache()
    assert result.seed_components == (0,)
    assert result.included_components == (0, 1, 2)
    assert result.selected_atom_indices == (0, 1, 2, 3, 4, 5)
    assert result.edges == ((0, 1), (1, 2), (2, 3))
    assert call_stats()["grow_component_graph"]["fallback"] == 1
    assert call_stats()["grow_component_graph"]["python"] == 1


def test_native_contact_growth_matches_python_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    if not native_function_available("grow_component_graph", refresh=True):
        pytest.skip("native grow_component_graph kernel is not built")
    comps = _component_ids()
    pairs = interaction_atom_pairs(comps, _interactions())
    native = grow_component_graph_native(comps, pairs, [0], generations=2)
    assert native is not None

    monkeypatch.setenv("MOLEVIA_DISABLE_NATIVE", "1")
    refresh_native_cache()
    try:
        py = grow_components_by_interactions(comps, _interactions(), [0], generations=2)
    finally:
        monkeypatch.delenv("MOLEVIA_DISABLE_NATIVE", raising=False)
        refresh_native_cache()

    assert native == (py.seed_components, py.included_components, py.selected_atom_indices, py.edges)


def test_environment_service_uses_native_contact_growth_when_available() -> None:
    if not native_function_available("grow_component_graph", refresh=True):
        pytest.skip("native grow_component_graph kernel is not built")
    reset_call_stats()
    result = grow_components_by_interactions(_component_ids(), _interactions(), [0], generations=1)
    assert result.included_components == (0, 1)
    assert call_stats()["grow_component_graph"]["native"] == 1
