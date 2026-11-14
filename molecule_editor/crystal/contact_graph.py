from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from molecule_editor.core.models import Molecule
from molecule_editor.crystal.analysis import component_ids


@dataclass(frozen=True)
class ContactGraphEdge:
    source_component: int
    target_component: int
    interaction_index: int
    kind: str
    atom_indices: tuple[int, ...] = ()

    def key(self) -> tuple[int, int]:
        return tuple(sorted((int(self.source_component), int(self.target_component))))  # type: ignore[return-value]


@dataclass(frozen=True)
class ContactGraph:
    component_count: int
    edges: tuple[ContactGraphEdge, ...]
    adjacency: dict[int, tuple[int, ...]] = field(default_factory=dict)

    def components(self) -> tuple[int, ...]:
        return tuple(range(int(self.component_count)))

    def connected_components(self) -> tuple[tuple[int, ...], ...]:
        seen: set[int] = set()
        comps: list[tuple[int, ...]] = []
        for node in self.components():
            if node in seen:
                continue
            group: list[int] = []
            q: deque[int] = deque([node])
            seen.add(node)
            while q:
                cur = q.popleft()
                group.append(cur)
                for nb in self.adjacency.get(cur, ()):
                    if nb not in seen:
                        seen.add(nb)
                        q.append(nb)
            comps.append(tuple(sorted(group)))
        return tuple(comps)

    def chains(self, *, max_length: int = 6, max_chains: int = 128) -> tuple[tuple[int, ...], ...]:
        """Return simple component paths as motif candidates."""
        out: list[tuple[int, ...]] = []
        max_len = max(2, int(max_length))
        for start in self.components():
            stack: list[tuple[int, tuple[int, ...]]] = [(start, (start,))]
            while stack and len(out) < int(max_chains):
                node, path = stack.pop()
                if len(path) >= 2:
                    out.append(path)
                if len(path) >= max_len:
                    continue
                for nb in sorted(self.adjacency.get(node, ()), reverse=True):
                    if nb in path:
                        continue
                    stack.append((nb, path + (nb,)))
        # Deduplicate reverse paths.
        unique: list[tuple[int, ...]] = []
        keys: set[tuple[int, ...]] = set()
        for path in out:
            key = min(path, tuple(reversed(path)))
            if key in keys:
                continue
            keys.add(key)
            unique.append(path)
        return tuple(unique[: int(max_chains)])

    def cycles(self, *, max_size: int = 8, max_cycles: int = 128) -> tuple[tuple[int, ...], ...]:
        """Return small graph cycles. This is intentionally conservative."""
        max_size = max(3, int(max_size))
        cycles: list[tuple[int, ...]] = []
        keys: set[tuple[int, ...]] = set()
        for start in self.components():
            stack: list[tuple[int, tuple[int, ...]]] = [(start, (start,))]
            while stack and len(cycles) < int(max_cycles):
                node, path = stack.pop()
                if len(path) > max_size:
                    continue
                for nb in self.adjacency.get(node, ()):
                    if nb == start and len(path) >= 3:
                        cyc = _canonical_cycle(path)
                        if cyc not in keys:
                            keys.add(cyc)
                            cycles.append(cyc)
                    elif nb not in path and nb >= start:
                        stack.append((nb, path + (nb,)))
        return tuple(cycles[: int(max_cycles)])


def _canonical_cycle(path: Sequence[int]) -> tuple[int, ...]:
    values = tuple(int(x) for x in path)
    rotations: list[tuple[int, ...]] = []
    for seq in (values, tuple(reversed(values))):
        for i in range(len(seq)):
            rotations.append(seq[i:] + seq[:i])
    return min(rotations)


def _interaction_atoms(item: Mapping[str, Any]) -> tuple[int, ...]:
    out: list[int] = []
    for key in ("atoms", "line"):
        value = item.get(key)
        if isinstance(value, (list, tuple)):
            for raw in value:
                try:
                    idx = int(raw)
                except Exception:
                    continue
                if idx not in out:
                    out.append(idx)
    return tuple(out)


def build_contact_graph(
    mol: Molecule,
    interactions: Sequence[Mapping[str, Any]],
    *,
    allowed_types: set[str] | None = None,
    require_intermolecular: bool = True,
) -> ContactGraph:
    comps = component_ids(mol)
    comp_count = len(set(comps)) if comps else 0
    edges: list[ContactGraphEdge] = []
    adjacency: dict[int, set[int]] = defaultdict(set)
    for ix, item in enumerate(interactions):
        kind = str(item.get("type", "interaction"))
        if allowed_types is not None and kind not in allowed_types:
            continue
        atoms = [i for i in _interaction_atoms(item) if 0 <= i < len(comps)]
        if len(atoms) < 2:
            continue
        cids = sorted({int(comps[i]) for i in atoms})
        if len(cids) < 2:
            if require_intermolecular:
                continue
            cids = [cids[0], cids[0]]
        a, b = int(cids[0]), int(cids[-1])
        if a != b:
            adjacency[a].add(b)
            adjacency[b].add(a)
        edges.append(ContactGraphEdge(a, b, int(ix), kind, tuple(atoms)))
    adj_tuple = {node: tuple(sorted(nbs)) for node, nbs in adjacency.items()}
    return ContactGraph(component_count=comp_count, edges=tuple(edges), adjacency=adj_tuple)


def graph_set_like_label(kind: str, components: Sequence[int], interaction_count: int) -> str:
    """Small graph-set-like label for display.

    This is deliberately not a full Etter graph-set implementation. It gives a
    compact motif hint while the full crystallographic notation remains future
    work.
    """
    prefix = "C" if len(components) > 2 else "D"
    if kind.endswith("cycle") or len(set(components)) >= 3 and interaction_count >= len(set(components)):
        prefix = "R"
    return f"{prefix}({len(set(components))};{int(interaction_count)})"
