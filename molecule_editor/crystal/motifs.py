from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from molecule_editor.crystal.analysis import component_ids, ring_geometry, find_small_rings
from molecule_editor.core.models import Molecule


@dataclass(frozen=True)
class ContactGrowStep:
    generation: int
    components: tuple[int, ...]
    atom_indices: tuple[int, ...]
    interaction_count: int = 0


@dataclass(frozen=True)
class ContactGrowHistory:
    seed_components: tuple[int, ...]
    steps: tuple[ContactGrowStep, ...]
    edges: tuple[tuple[int, int, str], ...] = field(default_factory=tuple)

    def final_atom_indices(self) -> tuple[int, ...]:
        if not self.steps:
            return tuple()
        return self.steps[-1].atom_indices


def _interaction_atom_indices(item: Mapping[str, Any]) -> list[int]:
    atoms = item.get("atoms") or item.get("line") or ()
    out: list[int] = []
    if isinstance(atoms, (list, tuple)):
        for value in atoms:
            try:
                out.append(int(value))
            except Exception:
                continue
    return out


def build_contact_grow_history(
    mol: Molecule,
    interactions: Sequence[Mapping[str, Any]],
    seed_atoms: Sequence[int],
    *,
    generations: int = 2,
) -> ContactGrowHistory:
    comps = component_ids(mol)
    if not comps:
        return ContactGrowHistory(tuple(), tuple(), tuple())
    seed_components = sorted({comps[int(i)] for i in seed_atoms if 0 <= int(i) < len(comps)})
    if not seed_components:
        return ContactGrowHistory(tuple(), tuple(), tuple())

    comp_to_atoms: dict[int, list[int]] = defaultdict(list)
    for atom_idx, cid in enumerate(comps):
        comp_to_atoms[int(cid)].append(int(atom_idx))

    graph: dict[int, set[int]] = defaultdict(set)
    edge_labels: set[tuple[int, int, str]] = set()
    for item in interactions:
        atom_ids = [i for i in _interaction_atom_indices(item) if 0 <= i < len(comps)]
        if len(atom_ids) < 2:
            continue
        c0 = comps[atom_ids[0]]
        for atom_id in atom_ids[1:]:
            c1 = comps[atom_id]
            if c0 == c1:
                continue
            a, b = sorted((int(c0), int(c1)))
            kind = str(item.get("type", "interaction"))
            graph[a].add(b)
            graph[b].add(a)
            edge_labels.add((a, b, kind))

    reached = set(seed_components)
    frontier = set(seed_components)
    steps: list[ContactGrowStep] = []
    max_gen = max(0, int(generations))
    for gen in range(max_gen + 1):
        atoms = sorted({idx for cid in reached for idx in comp_to_atoms.get(cid, [])})
        incident = sum(1 for a, b, _ in edge_labels if a in reached or b in reached)
        steps.append(ContactGrowStep(gen, tuple(sorted(reached)), tuple(atoms), incident))
        new: set[int] = set()
        for cid in frontier:
            new.update(graph.get(cid, set()))
        new.difference_update(reached)
        if not new:
            break
        reached.update(new)
        frontier = new

    return ContactGrowHistory(tuple(seed_components), tuple(steps), tuple(sorted(edge_labels)))


def contact_grow_history_text(history: ContactGrowHistory) -> str:
    lines = ["接触に基づく展開の履歴", "=" * 32]
    lines.append("Seed components: " + (", ".join(str(c) for c in history.seed_components) or "—"))
    lines.append(f"Interaction edges: {len(history.edges)}")
    lines.append("")
    lines.append(f"{'generation':>10}  {'components':>10}  {'atoms':>8}  {'incident contacts':>16}")
    for step in history.steps:
        lines.append(f"{step.generation:10d}  {len(step.components):10d}  {len(step.atom_indices):8d}  {step.interaction_count:16d}")
    return "\n".join(lines)


def ring_centroid_records(mol: Molecule, max_rings: int = 128) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for idx, ring in enumerate(find_small_rings(mol, max_rings=max_rings), start=1):
        centroid, normal = ring_geometry(mol, ring)
        records.append({
            "id": idx,
            "atoms": tuple(int(i) for i in ring),
            "centroid": centroid.tolist(),
            "normal": normal.tolist(),
        })
    return records
