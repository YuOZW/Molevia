from __future__ import annotations

import math

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.crystal.contact_graph import build_contact_graph, graph_set_like_label
from molecule_editor.crystal.contact_presets import apply_contact_preset, build_contact_grow_plan, contact_preset_by_id
from molecule_editor.crystal.motif_search import MotifSearchOptions, find_contact_graph_motifs, search_crystal_motifs
from molecule_editor.crystal.packing_similarity import (
    PackingSimilarityOptions,
    compare_packing_similarity,
    contact_network_jaccard,
    packing_shell_descriptor,
)
from molecule_editor.gui.crystal_contact_highlighter import ContactHighlightLayerState, build_contact_highlight_plan, build_contact_legend


def _crystal_like_molecule(name: str = "xtal", dx: float = 0.0) -> Molecule:
    atoms = [
        Atom("O", 0.0 + dx, 0.0, 0.0),
        Atom("H", 0.0 + dx, 0.0, 1.0),
        Atom("O", 0.0 + dx, 0.0, 2.6),
        Atom("C", 2.5 + dx, 0.0, 0.0),
        Atom("C", 3.9 + dx, 0.0, 0.0),
    ]
    bonds = [Bond(0, 1, 1), Bond(3, 4, 1)]
    return Molecule(name, "", atoms, bonds, metadata={"crystal_view": True})


def _interactions():
    return [
        {"type": "hbond", "atoms": (0, 1, 2), "line": (1, 2), "distance": 1.6, "angle": 172.0, "intermolecular": True, "label": "O-H...O"},
        {"type": "short_contact", "atoms": (2, 3), "line": (2, 3), "distance": 2.7, "intermolecular": True, "label": "O...C"},
        {"type": "pi_pi", "atoms": (3, 4), "line": (3, 4), "distance": 3.5, "intermolecular": False, "label": "ring"},
    ]


def test_contact_presets_and_grow_plan():
    mol = _crystal_like_molecule()
    hbond = contact_preset_by_id("hbond")
    filtered = apply_contact_preset(_interactions(), hbond, mol)
    assert len(filtered) == 1
    assert filtered[0]["type"] == "hbond"

    plan = build_contact_grow_plan(mol, _interactions(), [0], preset="all_inter", generations=2)
    assert plan.filtered_contact_count >= 2
    assert plan.history.steps
    assert 0 in plan.selected_atom_indices
    assert plan.as_dict()["preset_id"] == "all_inter"


def test_contact_graph_motifs_and_graph_set_like_labels():
    mol = _crystal_like_molecule()
    graph = build_contact_graph(mol, _interactions())
    assert graph.edges
    assert graph.connected_components()
    assert graph_set_like_label("chain", (0, 1), 1).startswith("D")

    motifs = find_contact_graph_motifs(mol, _interactions(), max_motifs=8)
    assert motifs
    assert any(m.metadata.get("graph_set_like") for m in motifs)

    all_motifs = search_crystal_motifs(mol, _interactions(), MotifSearchOptions(max_motifs=16))
    assert any(m.kind in {"contact_chain", "hbond_chain"} for m in all_motifs)


def test_highlight_plan_labels_legend_and_layer_state():
    mol = _crystal_like_molecule()
    state = ContactHighlightLayerState(show_labels=True, max_labels=2)
    plan = build_contact_highlight_plan(mol, _interactions(), [0, 1], layer_state=state)
    assert len(plan.records) == 2
    assert len(plan.labels) == 2
    assert plan.legend
    assert "legend" in plan.summary_text()
    assert build_contact_legend(_interactions())[0].count >= 1

    hidden = build_contact_highlight_plan(mol, _interactions(), [0], layer_state=ContactHighlightLayerState(show_selected=False))
    assert hidden.overlay_interactions() == []


def test_packing_similarity_shell_and_contact_network_metrics():
    ref = _crystal_like_molecule("ref")
    mob = _crystal_like_molecule("mob", dx=0.05)
    descriptor = packing_shell_descriptor(ref)
    assert descriptor.atom_count == 4
    assert descriptor.component_count >= 2
    assert set(descriptor.element_counts) >= {"O", "C"}

    j = contact_network_jaccard(_interactions(), _interactions())
    assert j == 1.0

    result = compare_packing_similarity(
        ref,
        mob,
        options=PackingSimilarityOptions(distance_cutoff=0.5, include_hydrogen=True),
        reference_interactions=_interactions(),
        mobile_interactions=_interactions(),
    )
    assert result.matched_atoms >= 4
    assert result.reference_shell is not None
    assert result.mobile_shell is not None
    assert result.contact_jaccard == 1.0
    assert result.rmsd is not None and math.isfinite(result.rmsd)
