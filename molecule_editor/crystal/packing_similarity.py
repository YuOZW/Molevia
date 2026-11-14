from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.crystal.analysis import component_ids, kabsch_transform


@dataclass(frozen=True)
class PackingSimilarityOptions:
    max_atoms: int = 300
    element_aware: bool = True
    distance_cutoff: float = 1.25
    include_hydrogen: bool = False
    shell_radius: float = 8.0
    centroid_tolerance: float = 3.0
    compare_contact_network: bool = True


@dataclass(frozen=True)
class PackingShellDescriptor:
    atom_count: int
    component_count: int
    centroid: tuple[float, float, float]
    inertia_eigenvalues: tuple[float, float, float]
    element_counts: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "atom_count": self.atom_count,
            "component_count": self.component_count,
            "centroid": list(self.centroid),
            "inertia_eigenvalues": list(self.inertia_eigenvalues),
            "element_counts": dict(self.element_counts),
        }


@dataclass(frozen=True)
class PackingShellMatch:
    reference_atom: int
    mobile_atom: int
    distance: float
    element: str


@dataclass(frozen=True)
class PackingSimilarityResult:
    reference_name: str
    mobile_name: str
    matched_atoms: int
    reference_atoms: int
    mobile_atoms: int
    rmsd: float | None
    match_fraction: float
    reference_components: int
    mobile_components: int
    contact_difference: dict[str, int] = field(default_factory=dict)
    contact_jaccard: float | None = None
    reference_shell: PackingShellDescriptor | None = None
    mobile_shell: PackingShellDescriptor | None = None
    notes: tuple[str, ...] = ()
    matches: tuple[PackingShellMatch, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "reference_name": self.reference_name,
            "mobile_name": self.mobile_name,
            "matched_atoms": self.matched_atoms,
            "reference_atoms": self.reference_atoms,
            "mobile_atoms": self.mobile_atoms,
            "rmsd": self.rmsd,
            "match_fraction": self.match_fraction,
            "reference_components": self.reference_components,
            "mobile_components": self.mobile_components,
            "contact_difference": dict(self.contact_difference),
            "contact_jaccard": self.contact_jaccard,
            "reference_shell": self.reference_shell.as_dict() if self.reference_shell is not None else None,
            "mobile_shell": self.mobile_shell.as_dict() if self.mobile_shell is not None else None,
            "notes": list(self.notes),
            "matches": [m.__dict__.copy() for m in self.matches],
        }


def _ckdtree(points):  # noqa: ANN001, ANN202
    from scipy.spatial import cKDTree

    return cKDTree(points)


def _selected_atoms(mol: Molecule, include_hydrogen: bool, max_atoms: int) -> list[int]:
    ids = [i for i, a in enumerate(mol.atoms) if include_hydrogen or a.symbol != "H"]
    if not ids:
        ids = list(range(len(mol.atoms)))
    return ids[: max(0, int(max_atoms))]


def _positions(mol: Molecule, ids: Sequence[int]) -> np.ndarray:
    return np.asarray([mol.atoms[i].pos() for i in ids], dtype=np.float64)


def _symbols(mol: Molecule, ids: Sequence[int]) -> list[str]:
    return [str(mol.atoms[i].symbol) for i in ids]


def _nearest_element_matches(
    ref_pos: np.ndarray,
    mob_pos_aligned: np.ndarray,
    ref_ids: Sequence[int],
    mob_ids: Sequence[int],
    ref_symbols: Sequence[str],
    mob_symbols: Sequence[str],
    *,
    cutoff: float,
    element_aware: bool,
) -> list[PackingShellMatch]:
    matches: list[PackingShellMatch] = []
    used_mobile: set[int] = set()
    if len(mob_pos_aligned) == 0 or len(ref_pos) == 0:
        return matches
    tree = _ckdtree(mob_pos_aligned)
    for local_ref, point in enumerate(ref_pos):
        # Query several neighbors so element-aware matching still has a chance
        # when the closest atom has a different type.
        k = min(8, len(mob_pos_aligned))
        dists, idxs = tree.query(point, k=k, distance_upper_bound=float(cutoff))
        if np.isscalar(dists):
            dists = np.asarray([dists], dtype=float)
            idxs = np.asarray([idxs], dtype=int)
        best: tuple[float, int] | None = None
        for dist, local_mob in zip(dists, idxs):
            if not np.isfinite(dist) or int(local_mob) >= len(mob_pos_aligned):
                continue
            if int(local_mob) in used_mobile:
                continue
            if element_aware and str(ref_symbols[local_ref]) != str(mob_symbols[int(local_mob)]):
                continue
            best = (float(dist), int(local_mob))
            break
        if best is None:
            continue
        used_mobile.add(best[1])
        matches.append(
            PackingShellMatch(
                reference_atom=int(ref_ids[local_ref]),
                mobile_atom=int(mob_ids[best[1]]),
                distance=float(best[0]),
                element=str(ref_symbols[local_ref]),
            )
        )
    return matches


def _contact_signature(interactions: Sequence[Mapping[str, Any]] | None) -> Counter[str]:
    counts: Counter[str] = Counter()
    for item in interactions or ():
        counts[str(item.get("type", "other"))] += 1
    return counts


def contact_signature_difference(
    reference_interactions: Sequence[Mapping[str, Any]] | None,
    mobile_interactions: Sequence[Mapping[str, Any]] | None,
) -> dict[str, int]:
    ref = _contact_signature(reference_interactions)
    mob = _contact_signature(mobile_interactions)
    keys = sorted(set(ref) | set(mob))
    return {key: int(mob.get(key, 0) - ref.get(key, 0)) for key in keys}



def packing_shell_descriptor(mol: Molecule, ids: Sequence[int] | None = None) -> PackingShellDescriptor:
    ids = list(ids if ids is not None else _selected_atoms(mol, include_hydrogen=False, max_atoms=len(mol.atoms)))
    if not ids:
        return PackingShellDescriptor(0, 0, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), {})
    pos = _positions(mol, ids)
    centroid = np.mean(pos, axis=0)
    centered = pos - centroid
    cov = centered.T @ centered / max(1, len(pos))
    try:
        eig = tuple(float(x) for x in np.linalg.eigvalsh(cov))
    except Exception:
        eig = (0.0, 0.0, 0.0)
    elements = Counter(_symbols(mol, ids))
    comps = component_ids(mol)
    comp_count = len({int(comps[i]) for i in ids if 0 <= int(i) < len(comps)}) if comps else 0
    return PackingShellDescriptor(
        atom_count=len(ids),
        component_count=comp_count,
        centroid=tuple(float(x) for x in centroid),
        inertia_eigenvalues=eig,
        element_counts=dict(elements),
    )


def contact_network_jaccard(
    reference_interactions: Sequence[Mapping[str, Any]] | None,
    mobile_interactions: Sequence[Mapping[str, Any]] | None,
) -> float | None:
    def edge_set(items: Sequence[Mapping[str, Any]] | None) -> set[tuple[str, str]]:
        out: set[tuple[str, str]] = set()
        for item in items or ():
            kind = str(item.get("type", "other"))
            atoms = item.get("atoms") or item.get("line") or ()
            if isinstance(atoms, (list, tuple)) and len(atoms) >= 2:
                out.add((kind, ";".join(str(int(a)) for a in atoms[:2] if str(a).lstrip("-").isdigit())))
            else:
                out.add((kind, str(item.get("label", ""))))
        return out
    ref = edge_set(reference_interactions)
    mob = edge_set(mobile_interactions)
    if not ref and not mob:
        return None
    return float(len(ref & mob) / max(1, len(ref | mob)))

def compare_packing_similarity(
    reference: Molecule,
    mobile: Molecule,
    *,
    options: PackingSimilarityOptions | None = None,
    reference_interactions: Sequence[Mapping[str, Any]] | None = None,
    mobile_interactions: Sequence[Mapping[str, Any]] | None = None,
) -> PackingSimilarityResult:
    opts = options or PackingSimilarityOptions()
    ref_ids = _selected_atoms(reference, opts.include_hydrogen, opts.max_atoms)
    mob_ids = _selected_atoms(mobile, opts.include_hydrogen, opts.max_atoms)
    ref_pos = _positions(reference, ref_ids)
    mob_pos = _positions(mobile, mob_ids)
    notes: list[str] = []
    if len(ref_pos) != len(mob_pos):
        notes.append(f"candidate atom counts differ: {len(ref_pos)} vs {len(mob_pos)}")
    n_seed = min(len(ref_pos), len(mob_pos))
    if n_seed < 3:
        return PackingSimilarityResult(
            reference.name,
            mobile.name,
            0,
            len(ref_pos),
            len(mob_pos),
            None,
            0.0,
            len(set(component_ids(reference))),
            len(set(component_ids(mobile))),
            contact_signature_difference(reference_interactions, mobile_interactions),
            contact_network_jaccard(reference_interactions, mobile_interactions) if opts.compare_contact_network else None,
            packing_shell_descriptor(reference, ref_ids),
            packing_shell_descriptor(mobile, mob_ids),
            tuple(notes + ["fewer than 3 seed atoms"]),
            tuple(),
        )
    try:
        r, t, _seed_rmsd = kabsch_transform(ref_pos[:n_seed], mob_pos[:n_seed])
        mob_aligned = mob_pos @ r + t
    except Exception as exc:
        return PackingSimilarityResult(
            reference.name,
            mobile.name,
            0,
            len(ref_pos),
            len(mob_pos),
            None,
            0.0,
            len(set(component_ids(reference))),
            len(set(component_ids(mobile))),
            contact_signature_difference(reference_interactions, mobile_interactions),
            contact_network_jaccard(reference_interactions, mobile_interactions) if opts.compare_contact_network else None,
            packing_shell_descriptor(reference, ref_ids),
            packing_shell_descriptor(mobile, mob_ids),
            tuple(notes + [str(exc)]),
            tuple(),
        )
    matches = _nearest_element_matches(
        ref_pos,
        mob_aligned,
        ref_ids,
        mob_ids,
        _symbols(reference, ref_ids),
        _symbols(mobile, mob_ids),
        cutoff=float(opts.distance_cutoff),
        element_aware=bool(opts.element_aware),
    )
    rmsd = float(np.sqrt(np.mean([m.distance * m.distance for m in matches]))) if matches else None
    denom = max(1, min(len(ref_pos), len(mob_pos)))
    return PackingSimilarityResult(
        reference.name,
        mobile.name,
        len(matches),
        len(ref_pos),
        len(mob_pos),
        rmsd,
        float(len(matches) / denom),
        len(set(component_ids(reference))),
        len(set(component_ids(mobile))),
        contact_signature_difference(reference_interactions, mobile_interactions),
        contact_network_jaccard(reference_interactions, mobile_interactions) if opts.compare_contact_network else None,
        packing_shell_descriptor(reference, ref_ids),
        packing_shell_descriptor(mobile, mob_ids),
        tuple(notes),
        tuple(matches),
    )


def packing_similarity_report(result: PackingSimilarityResult) -> str:
    lines = ["Packing similarity", "=" * 32]
    lines.append(f"Reference: {result.reference_name}")
    lines.append(f"Mobile:    {result.mobile_name}")
    lines.append(f"Matched atoms: {result.matched_atoms} / min({result.reference_atoms}, {result.mobile_atoms})")
    lines.append(f"Match fraction: {result.match_fraction:.3f}")
    lines.append(f"RMSD: {result.rmsd:.4f} Å" if result.rmsd is not None else "RMSD: —")
    lines.append(f"Components: reference={result.reference_components}, mobile={result.mobile_components}")
    if result.contact_jaccard is not None:
        lines.append(f"Contact network Jaccard: {result.contact_jaccard:.3f}")
    if result.reference_shell is not None and result.mobile_shell is not None:
        lines.append(f"Shells: ref components={result.reference_shell.component_count}, mobile components={result.mobile_shell.component_count}")
    if result.contact_difference:
        lines.append("Contact count difference (mobile-reference):")
        for key, value in sorted(result.contact_difference.items()):
            lines.append(f"  {key}: {value:+d}")
    if result.notes:
        lines.append("")
        lines.extend("Note: " + note for note in result.notes)
    return "\n".join(lines)


def build_packing_overlay_molecule(
    reference: Molecule,
    mobile: Molecule,
    result: PackingSimilarityResult,
) -> Molecule:
    """Create a simple overlay molecule using matched atom indices.

    The geometry is not re-aligned here because compare_packing_similarity keeps
    only matched distances.  This model is a safe placeholder for a future VTK
    overlay viewer and gives tests/docs a stable artifact to inspect.
    """
    atoms: list[Atom] = []
    colors: list[tuple[int, int, int]] = []
    for atom in reference.atoms:
        atoms.append(Atom(atom.symbol, atom.x, atom.y, atom.z, atom.charge))
        colors.append((55, 115, 220))
    offset = len(atoms)
    for atom in mobile.atoms:
        atoms.append(Atom(atom.symbol, atom.x, atom.y, atom.z, atom.charge))
        colors.append((230, 85, 55))
    bonds = [Bond(b.i, b.j, b.order) for b in reference.bonds]
    bonds.extend(Bond(offset + b.i, offset + b.j, b.order) for b in mobile.bonds)
    return Molecule(
        name=f"Packing overlay: {reference.name} + {mobile.name}",
        path="",
        atoms=atoms,
        bonds=bonds,
        source_format="overlay",
        comment=packing_similarity_report(result),
        metadata={
            "overlay_view": True,
            "packing_similarity": result.as_dict(),
            "atom_colors_u8": colors,
        },
        modified=True,
    )
