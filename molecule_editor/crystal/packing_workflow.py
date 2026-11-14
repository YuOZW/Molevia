from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np

from molecule_editor.core.models import Molecule
from molecule_editor.crystal.models import CrystalStructure
from molecule_editor.settings.dirty import mark_molecule_dirty


@dataclass(frozen=True)
class CrystalPackingPreset:
    """Mercury-like crystal packing preset descriptor.

    The preset is deliberately model-only so menus, tool panels, and tests can
    share one source of truth without importing Qt or VTK.
    """

    preset_id: str
    label: str
    mode: str | None = None
    counts: tuple[int, int, int] | None = None
    requires_selection: bool = False
    operation: str = "display_mode"
    description: str = ""


@dataclass(frozen=True)
class CrystalPackingState:
    """Serializable snapshot of the currently displayed crystal packing state."""

    display_mode: str
    display_label: str = ""
    packing_counts: tuple[int, int, int] | None = None
    cell_ranges: tuple[tuple[int, int], tuple[int, int], tuple[int, int]] | None = None
    color_by_molecule: bool = False
    selected_seed_records: tuple[Mapping[str, Any], ...] = ()
    environment_radius: float | None = None
    interaction_grow_generations: int | None = None
    view_axis: str | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "display_mode": self.display_mode,
            "display_label": self.display_label,
            "packing_counts": self.packing_counts,
            "cell_ranges": self.cell_ranges,
            "color_by_molecule": self.color_by_molecule,
            "selected_seed_records": [dict(item) for item in self.selected_seed_records],
            "environment_radius": self.environment_radius,
            "interaction_grow_generations": self.interaction_grow_generations,
            "view_axis": self.view_axis,
            "extra": dict(self.extra),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "CrystalPackingState":
        counts = data.get("packing_counts")
        ranges = data.get("cell_ranges")
        return cls(
            display_mode=str(data.get("display_mode") or "asymmetric"),
            display_label=str(data.get("display_label") or ""),
            packing_counts=_coerce_counts(counts) if counts is not None else None,
            cell_ranges=_coerce_ranges(ranges) if ranges is not None else None,
            color_by_molecule=bool(data.get("color_by_molecule", False)),
            selected_seed_records=tuple(dict(item) for item in (data.get("selected_seed_records") or []) if isinstance(item, Mapping)),
            environment_radius=_optional_float(data.get("environment_radius")),
            interaction_grow_generations=_optional_int(data.get("interaction_grow_generations")),
            view_axis=str(data.get("view_axis") or "") or None,
            extra=dict(data.get("extra") or {}) if isinstance(data.get("extra"), Mapping) else {},
        )


@dataclass(frozen=True)
class CrystalViewAlongAxisPlan:
    axis: str
    camera_direction: tuple[float, float, float]
    view_up: tuple[float, float, float]
    right: tuple[float, float, float]
    label: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "axis": self.axis,
            "camera_direction": self.camera_direction,
            "view_up": self.view_up,
            "right": self.right,
            "label": self.label,
        }


@dataclass(frozen=True)
class CrystalPackingUpdatePlan:
    preset_id: str
    active: bool
    regenerate_now: bool
    dirty_categories: tuple[str, ...] = ()
    message: str = ""


_AXIS_INDEX = {"a": 0, "b": 1, "c": 2, "x": 0, "y": 1, "z": 2}


def _coerce_counts(value: Any) -> tuple[int, int, int]:
    try:
        vals = tuple(int(x) for x in value)  # type: ignore[arg-type]
    except Exception:
        vals = (1, 1, 1)
    vals = (vals + (1, 1, 1))[:3]
    return tuple(max(1, min(8, int(x))) for x in vals)  # type: ignore[return-value]


def _coerce_ranges(value: Any) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int]]:
    try:
        parts = tuple(tuple(int(x) for x in item) for item in value)  # type: ignore[arg-type]
        if len(parts) == 3 and all(len(item) == 2 for item in parts):
            return parts  # type: ignore[return-value]
    except Exception:
        pass
    return ((0, 1), (0, 1), (0, 1))


def _optional_float(value: Any) -> float | None:
    try:
        out = float(value)
    except Exception:
        return None
    return out if np.isfinite(out) else None


def _optional_int(value: Any) -> int | None:
    try:
        return int(value)
    except Exception:
        return None


def _unit(vector: Sequence[float], fallback: Sequence[float] = (0.0, 0.0, 1.0)) -> np.ndarray:
    arr = np.asarray(vector, dtype=np.float64)
    norm = float(np.linalg.norm(arr))
    if not np.isfinite(norm) or norm <= 1.0e-12:
        arr = np.asarray(fallback, dtype=np.float64)
        norm = float(np.linalg.norm(arr)) or 1.0
    out = arr / norm
    out[np.abs(out) < 1.0e-12] = 0.0
    return out


def _tuple3(vector: Sequence[float]) -> tuple[float, float, float]:
    arr = np.asarray(vector, dtype=np.float64)
    arr[np.abs(arr) < 1.0e-12] = 0.0
    return tuple(float(x) for x in arr[:3])  # type: ignore[return-value]


def builtin_packing_presets() -> tuple[CrystalPackingPreset, ...]:
    return (
        CrystalPackingPreset("asu", "非対称単位", mode="asymmetric", description="非対称単位のみを表示します。"),
        CrystalPackingPreset("complete_asu", "非対称単位の完全分子", mode="complete_asymmetric_molecules", description="非対称単位境界で分割された分子を完全な形で表示します。"),
        CrystalPackingPreset("unit_cell", "単位胞", mode="unit_cell", description="単位胞を表示します。"),
        CrystalPackingPreset("packing_1x1x1", "Packing 1x1x1", mode="packing_1x1x1", counts=(1, 1, 1), description="1×1×1のPackingを表示します。"),
        CrystalPackingPreset("packing_2x2x2", "Packing 2x2x2", mode="packing_2x2x2", counts=(2, 2, 2), description="2×2×2のPackingを表示します。"),
        CrystalPackingPreset("packing_3x3x3", "Packing 3x3x3", mode="packing_3x3x3", counts=(3, 3, 3), description="Mercury風の3×3×3 Packingを表示します。"),
        CrystalPackingPreset("selected_molecule_around", "選択分子の周囲", requires_selection=True, operation="selected_around", description="選択分子の周囲を指定半径まで展開します。"),
        CrystalPackingPreset("contact_grow", "接触に基づく展開", requires_selection=True, operation="contact_grow", description="分子間接触の世代に基づいてPackingを展開します。"),
        CrystalPackingPreset("shell_grow", "シェル展開", requires_selection=True, operation="shell_grow", description="選択分子の周囲を放射状のシェルとして展開します。"),
    )


def packing_preset_by_id(preset_id: str) -> CrystalPackingPreset:
    normalized = str(preset_id or "").strip()
    aliases = {
        "asymmetric": "asu",
        "complete_asymmetric_molecules": "complete_asu",
        "3x3x3": "packing_3x3x3",
        "selected_environment": "selected_molecule_around",
        "selected_around": "selected_molecule_around",
    }
    normalized = aliases.get(normalized, normalized)
    for preset in builtin_packing_presets():
        if preset.preset_id == normalized:
            return preset
    raise KeyError(f"unknown crystal packing preset: {preset_id}")


def capture_packing_state(mol: Molecule) -> CrystalPackingState:
    state = CrystalPackingState(
        display_mode=str(mol.metadata.get("crystal_display_mode") or "asymmetric"),
        display_label=str(mol.metadata.get("crystal_display_label") or ""),
        packing_counts=_coerce_counts(mol.metadata.get("crystal_packing_counts")) if mol.metadata.get("crystal_packing_counts") is not None else None,
        cell_ranges=_coerce_ranges(mol.metadata.get("crystal_cell_ranges")) if mol.metadata.get("crystal_cell_ranges") is not None else None,
        color_by_molecule=bool(mol.metadata.get("crystal_color_by_molecule", False)),
        selected_seed_records=tuple(dict(item) for item in (mol.metadata.get("crystal_selected_seed_records") or []) if isinstance(item, Mapping)),
        environment_radius=_optional_float(mol.metadata.get("crystal_environment_radius")),
        interaction_grow_generations=_optional_int(mol.metadata.get("crystal_interaction_grow_generations")),
        view_axis=str(mol.metadata.get("crystal_view_axis") or "") or None,
        extra={
            "crystal_interaction_grow_radius": mol.metadata.get("crystal_interaction_grow_radius"),
            "crystal_shell_grow_shells": mol.metadata.get("crystal_shell_grow_shells"),
            "crystal_shell_grow_radius": mol.metadata.get("crystal_shell_grow_radius"),
        },
    )
    mol.metadata["crystal_packing_state"] = state.as_dict()
    return state


def restore_packing_state(mol: Molecule, state: CrystalPackingState | Mapping[str, Any] | None = None) -> CrystalPackingState:
    from molecule_editor.crystal.packing import apply_crystal_view_to_molecule
    from molecule_editor.crystal.custom_packing import apply_crystal_packing_to_molecule

    if state is None:
        state_data = mol.metadata.get("crystal_packing_state") or {}
        state = CrystalPackingState.from_dict(state_data if isinstance(state_data, Mapping) else {})
    elif isinstance(state, Mapping):
        state = CrystalPackingState.from_dict(state)
    before = state
    if before.packing_counts and str(before.display_mode) == "packing_custom":
        apply_crystal_packing_to_molecule(mol, *before.packing_counts, color_by_molecule=before.color_by_molecule)
    else:
        apply_crystal_view_to_molecule(mol, before.display_mode, color_by_molecule=before.color_by_molecule)
    mol.metadata["crystal_packing_state"] = before.as_dict()
    if before.view_axis:
        mol.metadata["crystal_view_axis"] = before.view_axis
    return before


def build_view_along_axis_plan(crystal_or_mol: CrystalStructure | Molecule, axis: str = "a") -> CrystalViewAlongAxisPlan:
    crystal = crystal_or_mol.metadata.get("crystal_structure") if isinstance(crystal_or_mol, Molecule) else crystal_or_mol
    if not isinstance(crystal, CrystalStructure):
        raise ValueError("CrystalStructure information is required to build a view-along-axis plan.")
    axis_key = str(axis or "a").lower()[0]
    axis_idx = _AXIS_INDEX.get(axis_key, 0)
    basis = np.asarray(crystal.cell.frac_to_cart, dtype=np.float64)
    direction = _unit(basis[axis_idx], (1.0, 0.0, 0.0))
    # Prefer the next crystallographic axis as view-up, projected away from the
    # viewing direction.  This keeps oblique cells readable and deterministic.
    up_candidate = np.asarray(basis[(axis_idx + 1) % 3], dtype=np.float64)
    up_candidate = up_candidate - direction * float(np.dot(up_candidate, direction))
    if float(np.linalg.norm(up_candidate)) <= 1.0e-9:
        up_candidate = np.asarray(basis[(axis_idx + 2) % 3], dtype=np.float64)
        up_candidate = up_candidate - direction * float(np.dot(up_candidate, direction))
    view_up = _unit(up_candidate, (0.0, 1.0, 0.0))
    right = _unit(np.cross(direction, view_up), (1.0, 0.0, 0.0))
    return CrystalViewAlongAxisPlan(
        axis={0: "a", 1: "b", 2: "c"}[axis_idx],
        camera_direction=_tuple3(direction),
        view_up=_tuple3(view_up),
        right=_tuple3(right),
        label=f"view along { {0: 'a', 1: 'b', 2: 'c'}[axis_idx] }",
    )


def store_view_along_axis(mol: Molecule, axis: str = "a") -> CrystalViewAlongAxisPlan:
    plan = build_view_along_axis_plan(mol, axis)
    mol.metadata["crystal_view_axis"] = plan.axis
    mol.metadata["crystal_view_axis_plan"] = plan.as_dict()
    return plan


def apply_view_along_axis_to_camera(camera: Any, mol: Molecule, axis: str = "a", *, center: Sequence[float] | None = None, distance: float | None = None) -> CrystalViewAlongAxisPlan:
    plan = store_view_along_axis(mol, axis)
    if center is None:
        if mol.atoms:
            coords = np.asarray([[atom.x, atom.y, atom.z] for atom in mol.atoms], dtype=np.float64)
            c = coords.mean(axis=0)
            span = float(np.max(np.linalg.norm(coords - c[None, :], axis=1))) if len(coords) else 10.0
        else:
            c = np.zeros(3, dtype=np.float64)
            span = 10.0
    else:
        c = np.asarray(center, dtype=np.float64)
        span = 10.0
    d = float(distance if distance is not None else max(20.0, span * 4.0))
    direction = np.asarray(plan.camera_direction, dtype=np.float64)
    pos = c + direction * d
    if hasattr(camera, "SetFocalPoint"):
        camera.SetFocalPoint(float(c[0]), float(c[1]), float(c[2]))
    if hasattr(camera, "SetPosition"):
        camera.SetPosition(float(pos[0]), float(pos[1]), float(pos[2]))
    if hasattr(camera, "SetViewUp"):
        camera.SetViewUp(*plan.view_up)
    return plan


def build_selected_molecule_around_packing(
    source: Molecule,
    selected_indices: Sequence[int],
    *,
    radius: float = 5.0,
    color_by_molecule: bool = False,
) -> Molecule:
    from molecule_editor.crystal.packing import build_selected_molecular_environment

    out = build_selected_molecular_environment(source, selected_indices, radius=float(radius), color_by_molecule=bool(color_by_molecule))
    out.metadata["crystal_display_mode"] = "selected_molecule_around"
    out.metadata["crystal_display_label"] = f"Selected molecule around {float(radius):.1f} Å"
    out.metadata["crystal_packing_preset_id"] = "selected_molecule_around"
    return out


def apply_selected_molecule_around_to_molecule(
    mol: Molecule,
    selected_indices: Sequence[int],
    *,
    radius: float = 5.0,
    color_by_molecule: bool | None = None,
) -> None:
    from molecule_editor.crystal.packing import _copy_keep_metadata

    if color_by_molecule is None:
        color_by_molecule = bool(mol.metadata.get("crystal_color_by_molecule", False))
    new_mol = build_selected_molecule_around_packing(mol, selected_indices, radius=float(radius), color_by_molecule=bool(color_by_molecule))
    _copy_keep_metadata(mol, new_mol)


def build_shell_grown_packing(
    source: Molecule,
    selected_indices: Sequence[int],
    *,
    shells: int = 1,
    shell_radius: float = 4.0,
    color_by_molecule: bool = False,
) -> Molecule:
    shell_count = max(1, min(8, int(shells)))
    radius = max(0.1, float(shell_radius)) * float(shell_count)
    out = build_selected_molecule_around_packing(source, selected_indices, radius=radius, color_by_molecule=bool(color_by_molecule))
    out.metadata["crystal_display_mode"] = "shell_grow"
    out.metadata["crystal_display_label"] = f"シェル展開 {shell_count}層 / {radius:.1f} Å"
    out.metadata["crystal_shell_grow_shells"] = shell_count
    out.metadata["crystal_shell_grow_radius"] = float(shell_radius)
    out.metadata["crystal_packing_preset_id"] = "shell_grow"
    return out


def apply_shell_grown_packing_to_molecule(
    mol: Molecule,
    selected_indices: Sequence[int],
    *,
    shells: int = 1,
    shell_radius: float = 4.0,
    color_by_molecule: bool | None = None,
) -> None:
    from molecule_editor.crystal.packing import _copy_keep_metadata

    if color_by_molecule is None:
        color_by_molecule = bool(mol.metadata.get("crystal_color_by_molecule", False))
    new_mol = build_shell_grown_packing(mol, selected_indices, shells=int(shells), shell_radius=float(shell_radius), color_by_molecule=bool(color_by_molecule))
    _copy_keep_metadata(mol, new_mol)


def apply_packing_preset_to_molecule(
    mol: Molecule,
    preset_id: str,
    *,
    selected_indices: Sequence[int] = (),
    radius: float = 5.0,
    generations: int = 1,
    shell_radius: float = 4.0,
    color_by_molecule: bool | None = None,
) -> CrystalPackingPreset:
    from molecule_editor.crystal.packing import apply_crystal_view_to_molecule, apply_interaction_grown_environment_to_molecule

    preset = packing_preset_by_id(preset_id)
    if color_by_molecule is None:
        color_by_molecule = bool(mol.metadata.get("crystal_color_by_molecule", False))
    selected = tuple(int(i) for i in selected_indices)
    if preset.requires_selection and not selected:
        raise ValueError(f"{preset.label} requires selected atoms.")
    if preset.operation == "display_mode":
        apply_crystal_view_to_molecule(mol, str(preset.mode or "asymmetric"), color_by_molecule=bool(color_by_molecule))
    elif preset.operation == "selected_around":
        apply_selected_molecule_around_to_molecule(mol, selected, radius=float(radius), color_by_molecule=bool(color_by_molecule))
    elif preset.operation == "shell_grow":
        apply_shell_grown_packing_to_molecule(mol, selected, shells=int(generations), shell_radius=float(shell_radius), color_by_molecule=bool(color_by_molecule))
    elif preset.operation == "contact_grow":
        apply_interaction_grown_environment_to_molecule(mol, selected, radius=float(radius), generations=int(generations), color_by_molecule=bool(color_by_molecule))
        mol.metadata["crystal_packing_preset_id"] = preset.preset_id
    else:
        raise ValueError(f"unsupported crystal packing preset operation: {preset.operation}")
    mol.metadata["crystal_packing_preset_id"] = preset.preset_id
    if preset.counts:
        mol.metadata["crystal_packing_counts"] = preset.counts
    capture_packing_state(mol)
    return preset


def apply_or_mark_packing_preset(
    mol: Molecule,
    preset_id: str,
    *,
    active: bool,
    selected_indices: Sequence[int] = (),
    radius: float = 5.0,
    generations: int = 1,
    shell_radius: float = 4.0,
) -> CrystalPackingUpdatePlan:
    """Apply a packing preset to the active structure or mark hidden structures dirty.

    This mirrors the DisplayGeometry cache policy: inactive crystal documents do
    not regenerate packing immediately; they only store the pending preset and a
    ``crystal_geometry`` dirty category.
    """

    preset = packing_preset_by_id(preset_id)
    if active:
        apply_packing_preset_to_molecule(
            mol,
            preset.preset_id,
            selected_indices=selected_indices,
            radius=float(radius),
            generations=int(generations),
            shell_radius=float(shell_radius),
        )
        return CrystalPackingUpdatePlan(preset.preset_id, active=True, regenerate_now=True, message=f"Applied {preset.label}")
    mol.metadata["crystal_pending_packing_preset_id"] = preset.preset_id
    mol.metadata["crystal_pending_packing_options"] = {
        "selected_indices": [int(i) for i in selected_indices],
        "radius": float(radius),
        "generations": int(generations),
        "shell_radius": float(shell_radius),
    }
    mark_molecule_dirty(mol, {"crystal_geometry"})
    return CrystalPackingUpdatePlan(
        preset.preset_id,
        active=False,
        regenerate_now=False,
        dirty_categories=("crystal_geometry",),
        message=f"Marked {preset.label} dirty for deferred regeneration",
    )
