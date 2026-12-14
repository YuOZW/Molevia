from __future__ import annotations

"""Render-only projections for per-instance crystal presentation settings."""

from collections import defaultdict
from copy import copy

from molecule_editor.core.models import Bond, Molecule
from molecule_editor.rendering.layers import SceneLayer


class FigurePresentationMixin:
    def _handle_crystal_figure_mouse_event(self, event) -> bool:
        if self._handle_crystal_label_mouse_event(event):
            return True
        if getattr(self, "_crystal_hirshfeld_pick_callback", None) is None:
            return False
        from molecule_editor.gui.crystal_external_field_view import handle_hirshfeld_mouse_event

        return handle_hirshfeld_mouse_event(self, event)

    def _current_actor_bundle(self):
        from molecule_editor.rendering.scene_builder import SceneActorBundle, compact_actors

        return SceneActorBundle(
            molecule_actors=compact_actors(self._figure_atom_actors or [self.atom_actor, self.atom_outline_actor]),
            bond_actors=compact_actors(self.bond_actors),
            crystal_cell_actors=compact_actors([self.crystal_cell_actor]),
            interaction_actors=compact_actors(self.crystal_overlay_actors),
            selection_actors=compact_actors(self.selection_actors),
            label_actors=compact_actors([item.actor for item in self.label_items]),
            orbital_actors=compact_actors(self.mo_actors),
            force_actors=compact_actors([self.force_arrow_actor, self.dipole_arrow_actor]),
        )

    def _component_indices_for_atom(self, atom_index: int) -> list[int]:
        from molecule_editor.core.selection_components import bond_graph_component_indices, component_indices_for_atom

        presentation = getattr(self, "crystal_figure_presentation", None)
        if presentation is None:
            return component_indices_for_atom(self.molecule, atom_index)
        if atom_index not in presentation.visible:
            return []
        bonds = [bond for bond in self.molecule.bonds if bond.i in presentation.visible and bond.j in presentation.visible]
        return bond_graph_component_indices(len(self.molecule.atoms), bonds, atom_index)

    def _set_selected_atoms(self, indices, *, emit: bool = True) -> None:
        self.selected_atoms = []
        if self.molecule is not None:
            n_atoms = len(self.molecule.atoms)
            presentation = getattr(self, "crystal_figure_presentation", None)
            seen = set()
            for raw in indices:
                try:
                    index = int(raw)
                except (TypeError, ValueError, OverflowError):
                    continue
                if 0 <= index < n_atoms and index not in seen and (presentation is None or index in presentation.visible):
                    self.selected_atoms.append(index)
                    seen.add(index)
        self.refresh_selection(render=True, emit=emit, source="set_selected_atoms")

    def select_all_atoms(self) -> None:
        if self.molecule is None:
            return
        presentation = getattr(self, "crystal_figure_presentation", None)
        self.selected_atoms = sorted(presentation.visible) if presentation is not None else list(range(len(self.molecule.atoms)))
        self.refresh_selection(render=True, emit=True, source="select_all_atoms")

    def invert_selection(self) -> None:
        if self.molecule is None:
            return
        selected = set(self.selected_atoms)
        presentation = getattr(self, "crystal_figure_presentation", None)
        visible = presentation.visible if presentation is not None else range(len(self.molecule.atoms))
        self.selected_atoms = [index for index in sorted(visible) if index not in selected]
        self.refresh_selection(render=True, emit=True, source="invert_selection")


def figure_presentation(molecule):
    if molecule is None or "crystal_figure_state" not in molecule.metadata:
        return None
    from molecule_editor.crystal.figure_state import resolve_figure_presentation

    return resolve_figure_presentation(molecule)


def projected_molecule(molecule: Molecule, indices, presentation, *, bonds=None, color_mode="Default", style_mode="Default") -> Molecule:
    """Create a temporary drawing input without editing the document arrays."""
    indices = tuple(indices)
    mapping = {old: new for new, old in enumerate(indices)}
    projected = copy(molecule)
    projected.atoms = [molecule.atoms[index] for index in indices]
    projected.bonds = [
        Bond(mapping[bond.i], mapping[bond.j], bond.order)
        for bond in (molecule.bonds if bonds is None else bonds)
        if bond.i in mapping and bond.j in mapping
    ]
    projected.metadata = dict(molecule.metadata)
    projected.metadata.pop("crystal_figure_state", None)
    projected.metadata["figure_source_indices"] = indices
    for key in ("crystal_instances", "crystal_component_ids"):
        values = molecule.metadata.get(key)
        if isinstance(values, (list, tuple)) and len(values) == len(molecule.atoms):
            projected.metadata[key] = [values[index] for index in indices]
    source_colors = molecule.metadata.get("atom_colors_u8")
    if source_colors is not None:
        import numpy as np

        colors = np.asarray(source_colors)
        if colors.shape == (len(molecule.atoms), 3):
            projected.metadata["atom_colors_u8"] = colors[list(indices)].tolist()
        else:
            projected.metadata.pop("atom_colors_u8", None)
    sizes = getattr(presentation, "sizes", {})
    projected.metadata["figure_atom_radius_scales"] = [sizes.get(index, 1.0) for index in indices]
    if presentation.colors:
        from molecule_editor.rendering.styles import atom_color_u8

        colors = projected.metadata.get("atom_colors_u8")
        projected.metadata["atom_colors_u8"] = [
            presentation.colors.get(index, colors[local] if colors is not None else atom_color_u8(molecule.atoms[index].symbol, color_mode, style_mode))
            for local, index in enumerate(indices)
        ]
    return projected


def instance_style(view, index: int) -> str:
    presentation = view.crystal_figure_presentation
    default = "Ellipsoid" if view.crystal_ellipsoid_visible else view.display_mode
    return presentation.styles.get(index, default)


def instance_radius(view, index: int) -> float:
    from molecule_editor.rendering.styles import atom_radius

    mode = instance_style(view, index)
    multiplier = 1.0 if mode == "Ellipsoid" else getattr(view.crystal_figure_presentation, "sizes", {}).get(index, 1.0)
    return atom_radius(view.molecule.atoms[index].symbol, mode) * multiplier


def _apply_opacity(actor, opacity) -> None:
    if opacity is None:
        return
    actor.GetProperty().SetOpacity(float(opacity))
    actor.ForceOpaqueOff()
    actor.ForceTranslucentOff()
    if opacity < 1.0:
        actor.ForceTranslucentOn()
    actor.figure_opacity = opacity


def build_figure_atoms(view) -> None:
    from molecule_editor.rendering.atoms import make_atom_glyph_actor, make_atom_polydata_silhouette_actor
    from molecule_editor.rendering.outlines import sync_outline_material
    from molecule_editor.rendering.crystal_overlay_actors import (
        build_thermal_ellipsoid_actor,
        build_thermal_ellipsoid_cross_lines_actor,
        build_thermal_ellipsoid_outline_actor,
    )
    from vtkmodules.util.numpy_support import numpy_to_vtkIdTypeArray
    import numpy as np

    presentation = view.crystal_figure_presentation
    view.molecule.metadata.pop("crystal_ellipsoid_outline_status", None)
    opacities = getattr(presentation, "opacities", {})
    sizes = getattr(presentation, "sizes", {})
    groups = defaultdict(list)
    for index in sorted(presentation.visible):
        mode = instance_style(view, index)
        point_scale = sizes.get(index, 1.0) if mode == "Line" else 1.0
        groups[(mode, opacities.get(index), point_scale)].append(index)
    for (mode, opacity, point_scale), indices in groups.items():
        molecule = projected_molecule(view.molecule, indices, presentation, color_mode=view.color_mode, style_mode=view.style_mode)
        if mode == "Ellipsoid":
            actor = build_thermal_ellipsoid_actor(
                molecule, color_mode=view.color_mode, style_mode=view.crystal_ellipsoid_style,
                probability=view.crystal_ellipsoid_probability,
            )
            poly = source = None
        else:
            actor, poly, source = make_atom_glyph_actor(
                molecule, mode, view.color_mode, view.style_mode, view._atom_glyph_high_quality,
                outline=view.outline_emphasis_enabled,
            )
            source_ids = numpy_to_vtkIdTypeArray(np.asarray(indices, dtype=np.int64), deep=True)
            source_ids.SetName("source_atom_index")
            poly.GetPointData().AddArray(source_ids)
        if actor is None:
            continue
        if mode == "Line":
            actor.GetProperty().SetPointSize(actor.GetProperty().GetPointSize() * point_scale)
        _apply_opacity(actor, opacity)
        sync_outline_material(actor)
        actor.figure_source_indices = tuple(indices)
        actor.figure_representation = mode
        view._figure_atom_actors.append(actor)
        view._add_actor(actor, SceneLayer.MOLECULE)
        if view.atom_actor is None:
            view.atom_actor, view.atom_polydata, view.atom_glyph_source = actor, poly, source
        if source is not None:
            view._figure_atom_sources.append((source, molecule))
        if mode == "Ellipsoid" and view.crystal_ellipsoid_style == "ortep":
            cross = build_thermal_ellipsoid_cross_lines_actor(molecule, probability=view.crystal_ellipsoid_probability)
            if cross is not None:
                _apply_opacity(cross, opacity)
                view._figure_atom_actors.append(cross)
                view._add_actor(cross, SceneLayer.MOLECULE)
        if view.outline_emphasis_enabled and (mode == "Ellipsoid" or source is not None):
            if mode == "Ellipsoid":
                outline = build_thermal_ellipsoid_outline_actor(actor, view.renderer.GetActiveCamera())
                if outline is None and getattr(actor, "adp_outline_status", None):
                    view.molecule.metadata["crystal_ellipsoid_outline_status"] = actor.adp_outline_status
            else:
                outline = make_atom_polydata_silhouette_actor(poly, source, mode, view.renderer.GetActiveCamera())
            if outline is not None:
                _apply_opacity(outline, opacity)
                view._figure_atom_actors.append(outline)
                view._figure_atom_outlines.append(outline)
                view._add_actor(outline, SceneLayer.MOLECULE)


def build_figure_bonds(view) -> None:
    from molecule_editor.rendering.bonds import make_batched_bond_actor_result
    from molecule_editor.rendering.outlines import apply_tube_outline

    presentation = view.crystal_figure_presentation
    opacities = getattr(presentation, "opacities", {})
    sizes = getattr(presentation, "sizes", {})
    groups = defaultdict(list)
    for bond in view.molecule.bonds:
        if bond.i not in presentation.visible or bond.j not in presentation.visible:
            continue
        left, right = instance_style(view, bond.i), instance_style(view, bond.j)
        if left in ("CPK", "VDW") and right in ("CPK", "VDW"):
            continue
        mode = "Line" if left == right == "Line" else "Ball-and-stick"
        opacity = min(opacities.get(bond.i, 1.0), opacities.get(bond.j, 1.0)) if bond.i in opacities or bond.j in opacities else None
        width = (sizes.get(bond.i, 1.0) + sizes.get(bond.j, 1.0)) / 2.0
        groups[(mode, opacity, width)].append(bond)
    for (mode, opacity, width), bonds in groups.items():
        indices = sorted({index for bond in bonds for index in (bond.i, bond.j)})
        molecule = projected_molecule(view.molecule, indices, presentation, bonds=bonds)
        result = make_batched_bond_actor_result(molecule, mode, view.color_mode, view.style_mode, view.bond_order_display_mode)
        if result is not None:
            _apply_opacity(result.actor, opacity)
            if result.use_tubes:
                tube = result.actor.GetMapper().GetInputAlgorithm()
                tube.SetRadius(tube.GetRadius() * width)
                if view.outline_emphasis_enabled:
                    apply_tube_outline(result.actor)
            else:
                result.actor.GetProperty().SetLineWidth(result.actor.GetProperty().GetLineWidth() * width)
            result.actor.figure_source_bonds = tuple((bond.i, bond.j) for bond in bonds)
            result.actor.figure_representation = mode
            view._add_actor(result.actor, SceneLayer.BOND)
            view.bond_actors.append(result.actor)


def contact_is_visible(view, item: dict) -> bool:
    presentation = getattr(view, "crystal_figure_presentation", None)
    if presentation is None:
        return True
    indices = item.get("atoms") or item.get("line")
    if indices is None:
        # Coordinate-only annotations have no atom identity to filter.
        return True
    try:
        return all(int(index) in presentation.visible for index in indices)
    except (TypeError, ValueError):
        return False
