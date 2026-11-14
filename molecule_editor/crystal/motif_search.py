from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from molecule_editor.core.models import Molecule
from molecule_editor.crystal.analysis import component_ids, find_small_rings, ring_geometry
from molecule_editor.crystal.contact_graph import build_contact_graph, graph_set_like_label


@dataclass(frozen=True)
class MotifSearchOptions:
    include_hydrogen_bond_chains: bool = True
    include_ring_motifs: bool = True
    include_contact_graph_chains: bool = True
    include_contact_graph_cycles: bool = True
    max_chain_length: int = 6
    max_cycle_size: int = 8
    max_motifs: int = 128


@dataclass(frozen=True)
class CrystalMotifRecord:
    motif_id: int
    kind: str
    label: str
    atom_indices: tuple[int, ...] = ()
    component_ids: tuple[int, ...] = ()
    interaction_indices: tuple[int, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "motif_id": self.motif_id,
            "kind": self.kind,
            "label": self.label,
            "atom_indices": list(self.atom_indices),
            "component_ids": list(self.component_ids),
            "interaction_indices": list(self.interaction_indices),
            "metadata": dict(self.metadata),
        }


def _interaction_atoms(item: Mapping[str, Any]) -> tuple[int, ...]:
    out: list[int] = []
    for key in ("atoms", "line"):
        value = item.get(key)
        if isinstance(value, (list, tuple)):
            for v in value:
                try:
                    iv = int(v)
                except Exception:
                    continue
                if iv not in out:
                    out.append(iv)
    return tuple(out)


def find_hydrogen_bond_motifs(
    mol: Molecule,
    interactions: Sequence[Mapping[str, Any]],
    *,
    max_chain_length: int = 6,
    max_motifs: int = 64,
    start_id: int = 1,
) -> list[CrystalMotifRecord]:
    """Find connected H-bond components as graph motifs.

    This is intentionally conservative: it does not claim full graph-set
    notation.  It groups intermolecular H-bond contacts by molecular component
    so the GUI can present Mercury-like motif candidates and highlight their
    atoms/interactions.
    """
    comps = component_ids(mol)
    if not comps:
        return []
    graph: dict[int, set[int]] = defaultdict(set)
    edge_interactions: dict[tuple[int, int], list[int]] = defaultdict(list)
    edge_atoms: dict[tuple[int, int], set[int]] = defaultdict(set)
    for idx, item in enumerate(interactions):
        if str(item.get("type")) != "hbond":
            continue
        atoms = [i for i in _interaction_atoms(item) if 0 <= i < len(comps)]
        if len(atoms) < 2:
            continue
        cids = sorted({int(comps[i]) for i in atoms})
        if len(cids) < 2:
            continue
        a, b = cids[0], cids[-1]
        graph[a].add(b)
        graph[b].add(a)
        key = tuple(sorted((a, b)))
        edge_interactions[key].append(idx)
        edge_atoms[key].update(atoms)

    seen_components: set[int] = set()
    records: list[CrystalMotifRecord] = []
    motif_id = int(start_id)
    for seed in sorted(graph):
        if seed in seen_components:
            continue
        reached: list[int] = []
        q: deque[int] = deque([seed])
        seen_components.add(seed)
        while q and len(reached) < max(1, int(max_chain_length)):
            node = q.popleft()
            reached.append(node)
            for nb in sorted(graph.get(node, set())):
                if nb not in seen_components:
                    seen_components.add(nb)
                    q.append(nb)
        if len(reached) < 2:
            continue
        atoms: set[int] = set()
        ixs: list[int] = []
        for a in reached:
            for b in graph.get(a, set()):
                if b not in reached:
                    continue
                key = tuple(sorted((a, b)))
                atoms.update(edge_atoms.get(key, set()))
                for ix in edge_interactions.get(key, []):
                    if ix not in ixs:
                        ixs.append(ix)
        records.append(
            CrystalMotifRecord(
                motif_id=motif_id,
                kind="hbond_chain",
                label=f"H-bond motif: {len(reached)} components, {len(ixs)} contacts",
                atom_indices=tuple(sorted(atoms)),
                component_ids=tuple(sorted(reached)),
                interaction_indices=tuple(sorted(ixs)),
                metadata={"chain_length": len(reached), "contact_count": len(ixs)},
            )
        )
        motif_id += 1
        if len(records) >= max_motifs:
            break
    return records


def find_ring_motifs(
    mol: Molecule,
    *,
    max_rings: int = 64,
    start_id: int = 1,
) -> list[CrystalMotifRecord]:
    records: list[CrystalMotifRecord] = []
    for offset, ring in enumerate(find_small_rings(mol, max_rings=max_rings)):
        centroid, normal = ring_geometry(mol, ring)
        records.append(
            CrystalMotifRecord(
                motif_id=start_id + offset,
                kind="ring_centroid",
                label=f"Ring motif: {len(ring)} atoms, centroid=({centroid[0]:.2f}, {centroid[1]:.2f}, {centroid[2]:.2f})",
                atom_indices=tuple(int(i) for i in ring),
                metadata={"centroid": centroid.tolist(), "normal": normal.tolist(), "ring_size": len(ring)},
            )
        )
    return records



def find_contact_graph_motifs(
    mol: Molecule,
    interactions: Sequence[Mapping[str, Any]],
    *,
    max_chain_length: int = 6,
    max_cycle_size: int = 8,
    max_motifs: int = 64,
    start_id: int = 1,
) -> list[CrystalMotifRecord]:
    """Find component-chain/cycle motifs from the contact graph.

    This is a Mercury-like exploration aid rather than a complete graph-set
    implementation.  The compact label is intentionally marked as graph-set-like
    through metadata so a future exact implementation can replace it safely.
    """
    graph = build_contact_graph(mol, interactions)
    records: list[CrystalMotifRecord] = []
    motif_id = int(start_id)
    edge_by_pair: dict[tuple[int, int], list[int]] = {}
    atoms_by_pair: dict[tuple[int, int], set[int]] = {}
    for edge in graph.edges:
        key = tuple(sorted((edge.source_component, edge.target_component)))
        edge_by_pair.setdefault(key, []).append(edge.interaction_index)
        atoms_by_pair.setdefault(key, set()).update(edge.atom_indices)

    def collect(path: Sequence[int]) -> tuple[tuple[int, ...], tuple[int, ...]]:
        ixs: list[int] = []
        atoms: set[int] = set()
        for a, b in zip(path, path[1:]):
            key = tuple(sorted((int(a), int(b))))
            for ix in edge_by_pair.get(key, []):
                if ix not in ixs:
                    ixs.append(ix)
            atoms.update(atoms_by_pair.get(key, set()))
        return tuple(sorted(atoms)), tuple(sorted(ixs))

    for chain in graph.chains(max_length=max_chain_length, max_chains=max_motifs):
        if len(records) >= max_motifs:
            break
        atoms, ixs = collect(chain)
        if not ixs:
            continue
        label = graph_set_like_label("chain", chain, len(ixs))
        records.append(
            CrystalMotifRecord(
                motif_id=motif_id,
                kind="contact_chain",
                label=f"Contact chain {label}: {len(chain)} components, {len(ixs)} contacts",
                atom_indices=atoms,
                component_ids=tuple(int(c) for c in chain),
                interaction_indices=ixs,
                metadata={"graph_set_like": label, "component_path": list(chain)},
            )
        )
        motif_id += 1
    remaining = max_motifs - len(records)
    if remaining <= 0:
        return records
    for cycle in graph.cycles(max_size=max_cycle_size, max_cycles=remaining):
        atoms, ixs = collect(tuple(cycle) + (cycle[0],))
        if not ixs:
            continue
        label = graph_set_like_label("cycle", cycle, len(ixs))
        records.append(
            CrystalMotifRecord(
                motif_id=motif_id,
                kind="contact_cycle",
                label=f"Contact ring {label}: {len(cycle)} components, {len(ixs)} contacts",
                atom_indices=atoms,
                component_ids=tuple(int(c) for c in cycle),
                interaction_indices=ixs,
                metadata={"graph_set_like": label, "component_cycle": list(cycle)},
            )
        )
        motif_id += 1
        if len(records) >= max_motifs:
            break
    return records

def search_crystal_motifs(
    mol: Molecule,
    interactions: Sequence[Mapping[str, Any]] | None = None,
    options: MotifSearchOptions | None = None,
) -> list[CrystalMotifRecord]:
    opts = options or MotifSearchOptions()
    records: list[CrystalMotifRecord] = []
    next_id = 1
    if opts.include_hydrogen_bond_chains:
        hb = find_hydrogen_bond_motifs(
            mol,
            interactions or (),
            max_chain_length=opts.max_chain_length,
            max_motifs=opts.max_motifs,
            start_id=next_id,
        )
        records.extend(hb)
        next_id += len(hb)
    if (opts.include_contact_graph_chains or opts.include_contact_graph_cycles) and len(records) < opts.max_motifs:
        graph_records = find_contact_graph_motifs(
            mol,
            interactions or (),
            max_chain_length=opts.max_chain_length,
            max_cycle_size=opts.max_cycle_size,
            max_motifs=opts.max_motifs - len(records),
            start_id=next_id,
        )
        if not opts.include_contact_graph_chains:
            graph_records = [r for r in graph_records if r.kind != "contact_chain"]
        if not opts.include_contact_graph_cycles:
            graph_records = [r for r in graph_records if r.kind != "contact_cycle"]
        records.extend(graph_records)
        next_id += len(graph_records)
    if opts.include_ring_motifs and len(records) < opts.max_motifs:
        ring_records = find_ring_motifs(mol, max_rings=opts.max_motifs - len(records), start_id=next_id)
        records.extend(ring_records)
    return records[: max(0, int(opts.max_motifs))]


def motif_search_report(records: Sequence[CrystalMotifRecord]) -> str:
    lines = ["Crystal motif search", "=" * 32]
    lines.append(f"motifs: {len(records)}")
    counts: dict[str, int] = {}
    for rec in records:
        counts[rec.kind] = counts.get(rec.kind, 0) + 1
    if counts:
        lines.append("types: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    lines.append("")
    for rec in records:
        atoms = ";".join(str(i + 1) for i in rec.atom_indices[:16])
        if len(rec.atom_indices) > 16:
            atoms += ";…"
        lines.append(f"#{rec.motif_id} [{rec.kind}] {rec.label}")
        lines.append(f"  atoms: {atoms or '—'}")
        graph_label = rec.metadata.get("graph_set_like") if isinstance(rec.metadata, dict) else None
        if graph_label:
            lines.append(f"  graph-set-like: {graph_label}")
    return "\n".join(lines)
