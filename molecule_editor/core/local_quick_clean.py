from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np

from molecule_editor.core.arrays import molecule_positions
from molecule_editor.core.models import Molecule
from molecule_editor.core.geometry_cleaner import (
    CleaningReport,
    _normalize_index_set,
    quick_clean_geometry,
    quick_clean_geometry_rdkit_mmff,
    quick_clean_geometry_rdkit_uff,
)


@dataclass(frozen=True)
class LocalQuickCleanPlan:
    """Atom sets used for a local quick-clean operation.

    ``selected_atom_indices`` are the user-selected seed atoms,
    ``mobile_atom_indices`` are the selected atoms expanded through the bond
    graph, and ``fixed_atom_indices`` are all atoms that must remain exactly at
    their original coordinates.  Frozen atom annotations are included in
    ``fixed_atom_indices`` even when they fall inside the local neighborhood.
    """

    selected_atom_indices: tuple[int, ...]
    mobile_atom_indices: tuple[int, ...]
    fixed_atom_indices: tuple[int, ...]
    frozen_atom_indices: tuple[int, ...] = ()


@dataclass(frozen=True)
class LocalQuickCleanResult:
    changed: bool
    report: CleaningReport
    plan: LocalQuickCleanPlan
    method: str = "internal"
    message: str = ""


def _graph_adjacency(mol: Molecule) -> list[list[int]]:
    n = len(mol.atoms)
    adjacency: list[list[int]] = [[] for _ in range(n)]
    seen: set[tuple[int, int]] = set()
    for bond in mol.bonds:
        i = int(bond.i)
        j = int(bond.j)
        if i == j or i < 0 or j < 0 or i >= n or j >= n:
            continue
        a, b = (i, j) if i < j else (j, i)
        if (a, b) in seen:
            continue
        seen.add((a, b))
        adjacency[a].append(b)
        adjacency[b].append(a)
    return adjacency


def _frozen_atom_indices_from_metadata(mol: Molecule) -> set[int]:
    """Return atom indices marked as frozen without creating new metadata."""

    n = len(mol.atoms)
    metadata = mol.metadata if isinstance(mol.metadata, dict) else {}
    raw = metadata.get("atom_properties", [])
    if not isinstance(raw, list):
        return set()
    frozen: set[int] = set()
    for idx, entry in enumerate(raw[:n]):
        if isinstance(entry, dict) and bool(entry.get("frozen", entry.get("fixed", False))):
            frozen.add(int(idx))
    return frozen


def local_quick_clean_plan(
    mol: Molecule,
    selected_atom_indices: Iterable[int],
    *,
    bond_shells: int = 1,
    fixed_atom_indices: Iterable[int] | None = None,
    include_frozen_atoms: bool = True,
) -> LocalQuickCleanPlan:
    """Build the local mobile/fixed atom sets for partial quick cleaning.

    The selected atoms are expanded through the molecular bond graph by
    ``bond_shells`` steps.  All atoms outside this local neighborhood are fixed,
    and explicitly fixed or frozen atoms remain fixed even when they are inside
    the selected neighborhood.
    """

    n = len(mol.atoms)
    selected = _normalize_index_set(selected_atom_indices, n)
    if not selected:
        raise ValueError("局所クリーンには対象原子を1個以上選択してください。")

    explicit_fixed = _normalize_index_set(fixed_atom_indices, n)
    frozen = _frozen_atom_indices_from_metadata(mol) if include_frozen_atoms else set()
    must_fix = explicit_fixed | frozen

    adjacency = _graph_adjacency(mol)
    mobile = set(selected)
    frontier = set(selected) - must_fix
    for _ in range(max(0, int(bond_shells))):
        nxt: set[int] = set()
        for idx in frontier:
            # Explicitly fixed/frozen atoms are barriers: the local clean should
            # not move them and should not grow the mobile region through them.
            if idx in must_fix:
                continue
            nxt.update(nbr for nbr in adjacency[idx] if nbr not in must_fix)
        nxt -= mobile
        if not nxt:
            break
        mobile.update(nxt)
        frontier = nxt

    mobile -= must_fix
    fixed = (set(range(n)) - mobile) | must_fix
    return LocalQuickCleanPlan(
        selected_atom_indices=tuple(sorted(selected)),
        mobile_atom_indices=tuple(sorted(mobile)),
        fixed_atom_indices=tuple(sorted(fixed)),
        frozen_atom_indices=tuple(sorted(frozen)),
    )


def _report_from_message(success: bool, message: str) -> CleaningReport:
    return CleaningReport(bool(success), str(message), 0, 0.0, 0.0, 0.0, 0.0)


def local_quick_clean_geometry(
    mol: Molecule,
    selected_atom_indices: Iterable[int],
    *,
    bond_shells: int = 1,
    method: str = "internal",
    strength: str = "normal",
    max_iterations: int = 180,
    rdkit_iterations: int | None = None,
    fixed_atom_indices: Iterable[int] | None = None,
    include_frozen_atoms: bool = True,
) -> tuple[np.ndarray, CleaningReport, LocalQuickCleanPlan]:
    """Return locally cleaned coordinates without mutating *mol*.

    ``method`` accepts ``internal``, ``uff``, ``mmff``, ``internal+uff`` and
    ``internal+mmff``.  In all cases, atoms outside the local plan and frozen
    atoms are passed as fixed atoms, so the returned coordinates can be applied
    safely as one undoable edit.
    """

    n = len(mol.atoms)
    if n == 0:
        raise ValueError("分子に原子がありません。")
    original_positions = molecule_positions(mol, dtype=np.float64)
    if original_positions.shape != (n, 3) or not np.all(np.isfinite(original_positions)):
        raise ValueError("座標に不正な値が含まれています。")

    plan = local_quick_clean_plan(
        mol,
        selected_atom_indices,
        bond_shells=bond_shells,
        fixed_atom_indices=fixed_atom_indices,
        include_frozen_atoms=include_frozen_atoms,
    )
    if not plan.mobile_atom_indices:
        return original_positions.copy(), _report_from_message(True, "可動原子がないため座標変更はありません。"), plan

    method_key = str(method or "internal").strip().lower().replace(" ", "")
    rdkit_iter = int(max(1, rdkit_iterations if rdkit_iterations is not None else max_iterations))
    fixed = set(plan.fixed_atom_indices)
    final_positions = original_positions.copy()
    report: CleaningReport

    def _restore_original_positions() -> None:
        for atom, pos in zip(mol.atoms, original_positions):
            atom.set_pos(pos)

    if method_key in {"internal", "builtin", "built-in", "native"}:
        final_positions, report = quick_clean_geometry(
            mol,
            max_iterations=max_iterations,
            strength=strength,
            fixed_atom_indices=fixed,
            mobile_atom_indices=plan.mobile_atom_indices,
        )
    elif method_key in {"uff", "rdkituff", "rdkit_uff"}:
        final_positions, report = quick_clean_geometry_rdkit_uff(
            mol,
            max_iterations=rdkit_iter,
            fixed_atom_indices=fixed,
        )
    elif method_key in {"mmff", "mmff94", "rdkitmmff", "rdkit_mmff"}:
        final_positions, report = quick_clean_geometry_rdkit_mmff(
            mol,
            max_iterations=rdkit_iter,
            fixed_atom_indices=fixed,
        )
    elif method_key in {"internal+uff", "builtin+uff", "internal->uff", "internaluff"}:
        quick_positions, quick_report = quick_clean_geometry(
            mol,
            max_iterations=max_iterations,
            strength=strength,
            fixed_atom_indices=fixed,
            mobile_atom_indices=plan.mobile_atom_indices,
        )
        try:
            for atom, pos in zip(mol.atoms, quick_positions):
                atom.set_pos(pos)
            final_positions, rdkit_report = quick_clean_geometry_rdkit_uff(
                mol,
                max_iterations=rdkit_iter,
                fixed_atom_indices=fixed,
            )
        finally:
            _restore_original_positions()
        report = CleaningReport(
            success=bool(quick_report.success and rdkit_report.success),
            message=f"{quick_report.message}; {rdkit_report.message}",
            iterations=int(quick_report.iterations + rdkit_report.iterations),
            initial_energy=float(quick_report.initial_energy),
            final_energy=float(rdkit_report.final_energy),
            max_displacement=float(rdkit_report.max_displacement),
            mean_displacement=float(rdkit_report.mean_displacement),
        )
    elif method_key in {"internal+mmff", "builtin+mmff", "internal->mmff", "internalmmff"}:
        quick_positions, quick_report = quick_clean_geometry(
            mol,
            max_iterations=max_iterations,
            strength=strength,
            fixed_atom_indices=fixed,
            mobile_atom_indices=plan.mobile_atom_indices,
        )
        try:
            for atom, pos in zip(mol.atoms, quick_positions):
                atom.set_pos(pos)
            final_positions, rdkit_report = quick_clean_geometry_rdkit_mmff(
                mol,
                max_iterations=rdkit_iter,
                fixed_atom_indices=fixed,
            )
        finally:
            _restore_original_positions()
        report = CleaningReport(
            success=bool(quick_report.success and rdkit_report.success),
            message=f"{quick_report.message}; {rdkit_report.message}",
            iterations=int(quick_report.iterations + rdkit_report.iterations),
            initial_energy=float(quick_report.initial_energy),
            final_energy=float(rdkit_report.final_energy),
            max_displacement=float(rdkit_report.max_displacement),
            mean_displacement=float(rdkit_report.mean_displacement),
        )
    else:
        raise ValueError(f"未知の局所クリーン method です: {method}")

    final_positions = np.asarray(final_positions, dtype=np.float64)
    if final_positions.shape != (n, 3) or not np.all(np.isfinite(final_positions)):
        raise ValueError("局所クリーン結果の座標が不正です。")
    for idx in plan.fixed_atom_indices:
        final_positions[int(idx)] = original_positions[int(idx)]
    return final_positions, report, plan


def apply_local_quick_clean(
    mol: Molecule,
    selected_atom_indices: Iterable[int],
    *,
    history=None,  # noqa: ANN001 - optional GeometryEditHistory-like object
    cleaner=None,  # noqa: ANN001 - test hook / custom cleaner
    **kwargs,
) -> LocalQuickCleanResult:
    """Mutate *mol* with one local quick-clean operation and rollback on failure.

    This helper is GUI-neutral so MainWindow, tests, and future editing panels
    can share the same invariant: either all coordinates are applied as one
    undo unit, or the molecule is restored to its exact pre-clean snapshot.
    """

    if bool(getattr(mol, "read_only", False)):
        raise PermissionError("read-only molecule cannot be quick-cleaned directly")

    from molecule_editor.core.edit_history import make_snapshot, restore_snapshot_data

    selected = tuple(sorted(_normalize_index_set(selected_atom_indices, len(mol.atoms))))
    snapshot = make_snapshot(mol, include_annotations=True)
    was_modified = bool(getattr(mol, "modified", False))
    original_positions = molecule_positions(mol, dtype=np.float64)
    try:
        if cleaner is not None:
            cleaned = cleaner(mol, selected)
            if len(cleaned) == 3:
                positions, report, plan = cleaned
            else:
                positions, report = cleaned
                plan = local_quick_clean_plan(mol, selected, **{k: v for k, v in kwargs.items() if k in {"bond_shells", "fixed_atom_indices", "include_frozen_atoms"}})
        else:
            positions, report, plan = local_quick_clean_geometry(mol, selected, **kwargs)
        positions = np.asarray(positions, dtype=np.float64)
        if positions.shape != original_positions.shape or not np.all(np.isfinite(positions)):
            raise ValueError("局所クリーン結果の座標が不正です。")
        if not bool(report.success):
            raise ValueError(report.message or "局所クリーンに失敗しました。")
        max_disp = float(np.max(np.linalg.norm(positions - original_positions, axis=1))) if positions.size else 0.0
        if max_disp < 1.0e-6:
            return LocalQuickCleanResult(False, report, plan, str(kwargs.get("method", "internal")), "変更はありません")
        if history is not None:
            history.push_undo(mol, snapshot)
        for atom, pos in zip(mol.atoms, positions):
            atom.set_pos(pos)
        mol.modified = True
        return LocalQuickCleanResult(True, report, plan, str(kwargs.get("method", "internal")), f"最大移動 {max_disp:.3f} Å")
    except Exception:
        restore_snapshot_data(mol, snapshot, mark_modified=was_modified)
        raise


