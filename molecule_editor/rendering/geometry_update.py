from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence, Tuple

from molecule_editor.core.models import AROMATIC_BOND_ORDER, Molecule, normalize_bond_order


@dataclass(frozen=True)
class GeometryRefreshSignature:
    """Stable scene identity for coordinate-only refresh decisions.

    The signature intentionally excludes atom coordinates.  If it stays equal
    while positions change, the VTK pipelines can often be updated by replacing
    point arrays instead of rebuilding all actors.  Phase 1 is conservative and
    covers ordinary molecular live edits; later phases can extend this to more
    overlay-heavy scenes.
    """

    atom_count: int
    atom_symbols: Tuple[str, ...]
    bonds: Tuple[Tuple[int, int, int], ...]
    display_mode: str
    color_mode: str
    style_mode: str
    bond_order_display_mode: str
    atom_label_mode: str
    outline_emphasis_enabled: bool
    crystal_view: bool
    crystal_ellipsoid_visible: bool
    has_cube: bool
    force_arrows_visible: bool
    dipole_arrow_visible: bool
    overlay_display_signature: Tuple[Tuple[object, ...], ...] = ()
    surface_outlines: bool = False


def normalized_bond_signature(mol: Molecule) -> Tuple[Tuple[int, int, int], ...]:
    """Return a deterministic topology signature for molecule bonds."""

    bonds: list[tuple[int, int, int]] = []
    n_atoms = len(mol.atoms)
    for bond in mol.bonds:
        try:
            i = int(bond.i)
            j = int(bond.j)
        except Exception:
            continue
        if i == j or not (0 <= i < n_atoms and 0 <= j < n_atoms):
            continue
        a, b = (i, j) if i < j else (j, i)
        bonds.append((a, b, normalize_bond_order(getattr(bond, "order", 1))))
    bonds.sort()
    return tuple(bonds)


def has_aromatic_bond(signature_or_bonds: Iterable[tuple[int, int, int]]) -> bool:
    return any(int(order) == AROMATIC_BOND_ORDER for _i, _j, order in signature_or_bonds)


def geometry_refresh_signature(
    mol: Molecule | None,
    *,
    display_mode: str,
    color_mode: str,
    style_mode: str,
    bond_order_display_mode: str,
    atom_label_mode: str,
    outline_emphasis_enabled: bool,
    surface_outlines: bool = False,
    crystal_ellipsoid_visible: bool = False,
    force_arrows_visible: bool = False,
    dipole_arrow_visible: bool = False,
) -> GeometryRefreshSignature | None:
    if mol is None:
        return None
    metadata = getattr(mol, "metadata", {}) or {}
    atom_symbols = tuple(str(getattr(atom, "symbol", "")) for atom in mol.atoms)
    bonds = normalized_bond_signature(mol)
    overlay_display_signature = tuple(
        (
            bool(layer.get("visible", True)),
            tuple(int(value) for value in (layer.get("color") or ())),
            round(float(layer.get("opacity", 1.0)), 8),
            str(layer.get("name", "")),
        )
        for layer in (metadata.get("overlay_layers") or [])
        if isinstance(layer, dict)
    )
    return GeometryRefreshSignature(
        atom_count=len(mol.atoms),
        atom_symbols=atom_symbols,
        bonds=bonds,
        display_mode=str(display_mode),
        color_mode=str(color_mode),
        style_mode=str(style_mode),
        bond_order_display_mode=str(bond_order_display_mode),
        atom_label_mode=str(atom_label_mode),
        outline_emphasis_enabled=bool(outline_emphasis_enabled),
        surface_outlines=bool(surface_outlines),
        crystal_view=bool(metadata.get("crystal_view")),
        crystal_ellipsoid_visible=bool(crystal_ellipsoid_visible),
        has_cube=bool(getattr(mol, "cube", None) is not None),
        force_arrows_visible=bool(force_arrows_visible),
        dipole_arrow_visible=bool(dipole_arrow_visible),
        overlay_display_signature=overlay_display_signature,
    )


@dataclass(frozen=True)
class GeometryOnlyRefreshDecision:
    allowed: bool
    reason: str


def geometry_only_refresh_decision(
    previous: GeometryRefreshSignature | None,
    current: GeometryRefreshSignature | None,
) -> GeometryOnlyRefreshDecision:
    """Return whether the scene can use the Phase-1 geometry-only path."""

    if previous is None or current is None:
        return GeometryOnlyRefreshDecision(False, "missing_signature")
    if previous != current:
        return GeometryOnlyRefreshDecision(False, "signature_changed")
    if current.crystal_view:
        return GeometryOnlyRefreshDecision(False, "crystal_view")
    if current.crystal_ellipsoid_visible:
        return GeometryOnlyRefreshDecision(False, "crystal_ellipsoid")
    if current.has_cube:
        return GeometryOnlyRefreshDecision(False, "cube_attached")
    if current.force_arrows_visible or current.dipole_arrow_visible:
        return GeometryOnlyRefreshDecision(False, "arrow_overlay")
    if current.outline_emphasis_enabled and not current.surface_outlines:
        # Only separate silhouette pipelines need rebuilding. In-place shaders
        # follow the updated atom positions and tube endpoints automatically.
        return GeometryOnlyRefreshDecision(False, "outline_emphasis")
    if current.bond_order_display_mode != "Single" and has_aromatic_bond(current.bonds):
        # Aromatic dotted segments can change segment counts as bond lengths
        # change.  Full refresh keeps line/cell arrays correct.
        return GeometryOnlyRefreshDecision(False, "aromatic_explicit_bonds")
    return GeometryOnlyRefreshDecision(True, "ok")
