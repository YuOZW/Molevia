from __future__ import annotations

from typing import Any

from molecule_editor.core.arrays import molecule_positions
from molecule_editor.core.performance import perf_event, perf_span
from molecule_editor.rendering.geometry_update import (
    GeometryRefreshSignature,
    geometry_only_refresh_decision,
    geometry_refresh_signature,
)
from molecule_editor.utils.lazy_numpy import np


def _numpy_to_vtk(*args: Any, **kwargs: Any) -> Any:
    from vtkmodules.util import numpy_support

    return numpy_support.numpy_to_vtk(*args, **kwargs)


def _make_bond_polydata_for_geometry_update(*args: Any, **kwargs: Any) -> tuple[Any, int]:
    from molecule_editor.rendering.bonds import make_bond_polydata_for_geometry_update

    return make_bond_polydata_for_geometry_update(*args, **kwargs)


class GeometryOnlyRefreshMixin:
    """Coordinate-only VTK refresh helpers.

    Phase 1 intentionally serves conservative live-edit cases.  If topology,
    element symbols, visual style, crystal overlays, cube/arrow overlays, or
    outline-emphasis state changed, the method declines and callers fall back to
    the existing full scene rebuild.
    """

    def _geometry_refresh_signature_for_molecule(self, molecule: Any) -> GeometryRefreshSignature | None:
        """Return the current visual/topology signature for an arbitrary molecule.

        ``refresh_geometry_only`` compares the last fully built scene signature
        with the currently displayed molecule.  Same-topology document/frame
        switches need the same comparison before ``self.molecule`` is assigned,
        so keep the signature construction in one reusable helper.
        """

        metadata = getattr(molecule, "metadata", {})
        if any(metadata.get(key) for key in ("crystal_figure_state", "crystal_external_fields", "crystal_analysis_layers")):
            return None
        return geometry_refresh_signature(
            molecule,
            display_mode=getattr(self, "display_mode", ""),
            color_mode=getattr(self, "color_mode", ""),
            style_mode=getattr(self, "style_mode", ""),
            bond_order_display_mode=getattr(self, "bond_order_display_mode", ""),
            atom_label_mode=getattr(self, "atom_label_mode", ""),
            outline_emphasis_enabled=getattr(self, "outline_emphasis_enabled", False),
            surface_outlines=bool(
                getattr(getattr(self, "atom_actor", None), "molevia_gpu_outline", None)
                and not getattr(self, "bond_outline_actors", None)
            ),
            crystal_ellipsoid_visible=getattr(self, "crystal_ellipsoid_visible", False),
            force_arrows_visible=bool(getattr(self, "force_arrows_visible", False) and getattr(self, "force_vectors", None) is not None),
            dipole_arrow_visible=bool(getattr(self, "dipole_arrow_visible", False) and getattr(self, "dipole_vector", None) is not None),
        )

    def _current_geometry_refresh_signature(self) -> GeometryRefreshSignature | None:
        return self._geometry_refresh_signature_for_molecule(getattr(self, "molecule", None))

    def _geometry_only_switch_decision_for_molecule(self, molecule: Any, *, atom_count: int = 0, bond_count: int = 0):
        previous_signature = getattr(self, "_geometry_refresh_signature", None)
        next_signature = self._geometry_refresh_signature_for_molecule(molecule) if molecule is not None else None
        decision = geometry_only_refresh_decision(previous_signature, next_signature)
        with perf_span(
            "gui.molecule_view.set_molecule.geometry_only_switch_decision",
            allowed=bool(decision.allowed),
            reason=decision.reason,
            atom_count=atom_count,
            bond_count=bond_count,
        ):
            perf_event(
                "gui.molecule_view.set_molecule_geometry_only_switch_decision",
                allowed=bool(decision.allowed),
                reason=decision.reason,
                atom_count=atom_count,
                bond_count=bond_count,
            )
        return decision

    def _try_geometry_only_molecule_switch(self, *, reset_camera: bool, atom_count: int = 0, bond_count: int = 0) -> bool:
        with perf_span(
            "gui.molecule_view.set_molecule.geometry_only_refresh_call",
            reset_camera=reset_camera,
            atom_count=atom_count,
            bond_count=bond_count,
        ):
            applied = bool(self.refresh_geometry_only(render=False, source="set_molecule_same_topology"))
            if not applied:
                perf_event(
                    "gui.molecule_view.set_molecule_geometry_only_switch_fallback",
                    reason="geometry_refresh_failed",
                    reset_camera=bool(reset_camera),
                    atom_count=atom_count,
                    bond_count=bond_count,
                )
                return False
            if reset_camera:
                self.renderer.ResetCamera()
                self._focus_camera_on_molecule_center()
            self._update_zoom_limits()
            self._render()
            perf_event(
                "gui.molecule_view.set_molecule_geometry_only_switch_applied",
                reset_camera=bool(reset_camera),
                atom_count=atom_count,
                bond_count=bond_count,
            )
            return True

    def _record_full_geometry_refresh_signature(self) -> None:
        self._geometry_refresh_signature = self._current_geometry_refresh_signature()
        perf_event(
            "gui.molecule_view.geometry_refresh_signature_recorded",
            atom_count=len(getattr(getattr(self, "molecule", None), "atoms", []) or []),
            bond_count=len(getattr(getattr(self, "molecule", None), "bonds", []) or []),
            has_signature=self._geometry_refresh_signature is not None,
        )

    def _update_atom_polydata_points_for_geometry_only(self) -> bool:
        mol = getattr(self, "molecule", None)
        poly = getattr(self, "atom_polydata", None)
        if mol is None or poly is None:
            return False
        points = poly.GetPoints() if hasattr(poly, "GetPoints") else None
        if points is None or int(points.GetNumberOfPoints()) != len(mol.atoms):
            return False
        positions = np.ascontiguousarray(molecule_positions(mol, dtype=np.float32))
        points.SetData(_numpy_to_vtk(positions, deep=True))
        points.Modified()
        poly.Modified()
        return True

    def _update_bond_polydata_points_for_geometry_only(self) -> bool:
        mol = getattr(self, "molecule", None)
        if mol is None:
            return False
        effective_order_mode = getattr(self, "_bond_geometry_effective_order_mode", getattr(self, "bond_order_display_mode", "Explicit"))
        effective_display_mode = getattr(self, "_bond_geometry_effective_display_mode", getattr(self, "display_mode", ""))
        new_poly, new_n_lines = _make_bond_polydata_for_geometry_update(mol, effective_display_mode, effective_order_mode)
        cur_poly = getattr(self, "bond_geometry_polydata", None)
        if new_poly is None:
            return cur_poly is None and int(getattr(self, "bond_geometry_n_lines", 0) or 0) == 0
        if cur_poly is None:
            return False
        cur_points = cur_poly.GetPoints() if hasattr(cur_poly, "GetPoints") else None
        new_points = new_poly.GetPoints() if hasattr(new_poly, "GetPoints") else None
        cur_lines = cur_poly.GetLines() if hasattr(cur_poly, "GetLines") else None
        new_lines = new_poly.GetLines() if hasattr(new_poly, "GetLines") else None
        if cur_points is None or new_points is None or cur_lines is None or new_lines is None:
            return False
        if int(getattr(self, "bond_geometry_n_lines", 0) or 0) != int(new_n_lines):
            return False
        if int(cur_points.GetNumberOfPoints()) != int(new_points.GetNumberOfPoints()):
            return False
        if int(cur_lines.GetNumberOfCells()) != int(new_lines.GetNumberOfCells()):
            return False
        cur_points.SetData(new_points.GetData())
        cur_points.Modified()
        cur_poly.Modified()
        return True

    def _refresh_selection_and_labels_after_geometry_only(self) -> None:
        self._remove_actors(getattr(self, "selection_actors", []) or [])
        self.selection_actors.clear()
        self._build_selection_highlights()
        self._remove_actors([item.actor for item in (getattr(self, "label_items", []) or [])])
        self.label_items.clear()
        self._build_labels()

    def refresh_geometry_only(self, *, render: bool = True, source: str = "geometry_edit") -> bool:
        mol = getattr(self, "molecule", None)
        atom_count = len(getattr(mol, "atoms", []) or []) if mol is not None else 0
        bond_count = len(getattr(mol, "bonds", []) or []) if mol is not None else 0
        with perf_span("gui.molecule_view.geometry_only_refresh", source=source, atom_count=atom_count, bond_count=bond_count):
            previous = getattr(self, "_geometry_refresh_signature", None)
            current = self._current_geometry_refresh_signature()
            decision = geometry_only_refresh_decision(previous, current)
            perf_event(
                "gui.molecule_view.geometry_only_refresh_decision",
                source=source,
                allowed=bool(decision.allowed),
                reason=decision.reason,
                atom_count=atom_count,
                bond_count=bond_count,
            )
            if not decision.allowed:
                return False
            with perf_span("gui.molecule_view.geometry_only_refresh.update_atoms", source=source):
                if not self._update_atom_polydata_points_for_geometry_only():
                    perf_event("gui.molecule_view.geometry_only_refresh_fallback", source=source, reason="atom_polydata_update_failed")
                    return False
            with perf_span("gui.molecule_view.geometry_only_refresh.update_bonds", source=source):
                if not self._update_bond_polydata_points_for_geometry_only():
                    perf_event("gui.molecule_view.geometry_only_refresh_fallback", source=source, reason="bond_polydata_update_failed")
                    return False
            with perf_span("gui.molecule_view.geometry_only_refresh.refresh_overlays", source=source):
                self.normalize_selection(emit=False)
                self._refresh_selection_and_labels_after_geometry_only()
                self._sync_scene_layers()
                self._update_zoom_limits()
            if render:
                self._render()
            perf_event("gui.molecule_view.geometry_only_refresh_applied", source=source, atom_count=atom_count, bond_count=bond_count)
            return True
