from __future__ import annotations

"""First-visual staging for large and multi-frame molecular documents."""

from molecule_editor.core.startup_trace import startup_call, startup_mark


def _metadata(view: object) -> dict[str, object]:
    mol = getattr(view, "molecule", None)
    metadata = getattr(mol, "metadata", None)
    return metadata if isinstance(metadata, dict) else {}


def _should_stage(view: object) -> bool:
    mol = getattr(view, "molecule", None)
    if mol is None:
        return False
    policy = getattr(view, "_large_scene_lod_policy", None)
    if bool(getattr(policy, "enabled", False)):
        return True
    metadata = _metadata(view)
    return int(metadata.get("frame_count", metadata.get("multi_structure_count", 1)) or 1) > 1


def _prepare_camera(view: object, *, reset_camera: bool) -> None:
    if reset_camera:
        view.renderer.ResetCamera()
        figure = _metadata(view).get("crystal_figure_state") or {}
        if not (figure.get("show_crystal_axes") and view.crystal_cell_visible):
            view._focus_camera_on_molecule_center()
    view._update_zoom_limits()


def _build_post_visual_details(view: object) -> None:
    startup_call("molecule_view.build_selection", view._build_selection_highlights)
    startup_call("molecule_view.build_labels", view._build_labels)
    if view.force_arrows_visible and view.force_vectors is not None:
        view._build_force_arrow_actor()
    if view.dipole_arrow_visible and view.dipole_vector is not None:
        view._build_dipole_arrow_actor()
    view.refresh_mo_display(render=False)
    if _metadata(view).get("crystal_external_fields"):
        from molecule_editor.gui.crystal_external_field_view import refresh_external_field_view

        refresh_external_field_view(view)
    if _metadata(view).get("crystal_analysis_layers"):
        from molecule_editor.gui.crystal_analysis_view import refresh_analysis_view

        refresh_analysis_view(view)


def clear_saved_analysis_view(view):
    if getattr(view, "_crystal_external_field_actors", None):
        from molecule_editor.gui.crystal_external_field_view import clear_external_field_view

        clear_external_field_view(view)
    if getattr(view, "_crystal_analysis_actors", None):
        from molecule_editor.gui.crystal_analysis_view import clear_analysis_view

        clear_analysis_view(view)


def build_scene_with_first_visual_staging(view: object, *, reset_camera: bool) -> None:
    """Build and render the current molecule while exposing first-visual stages."""

    mol = view.molecule
    atom_count = len(getattr(mol, "atoms", ()) or ())
    bond_count = len(getattr(mol, "bonds", ()) or ())
    metadata = _metadata(view)
    initial_visual = not bool(metadata.get("_molevia_first_visual_committed"))
    staged = bool(initial_visual and _should_stage(view))

    if staged:
        startup_call("molecule_view.build_atoms", view._build_atoms, atom_count=atom_count)
        startup_call("molecule_view.build_crystal_cell", view._build_crystal_cell)
        view._sync_scene_layers()
        _prepare_camera(view, reset_camera=reset_camera)
        startup_call("molecule_view.render_atoms_stage", view._render)
        startup_mark("first_atoms_visible", atom_count=atom_count, bond_count=bond_count)

        startup_call("molecule_view.build_bonds", view._build_bonds, bond_count=bond_count)
        startup_call("molecule_view.build_crystal_overlays", view._build_crystal_overlays)
        view._sync_scene_layers()
        startup_call("molecule_view.render_bonds_stage", view._render)
        startup_mark("first_bonds_visible", atom_count=atom_count, bond_count=bond_count)
        startup_mark("first_visual_commit", atom_count=atom_count, bond_count=bond_count, staged=True)
        metadata["_molevia_first_visual_committed"] = True

        _build_post_visual_details(view)
        view._sync_scene_layers()
        view._record_full_geometry_refresh_signature()
        # Details are normally omitted by large-scene preview policy; for a
        # multi-frame normal-quality scene, commit the requested quality now.
        if not bool(getattr(view._large_scene_lod_policy, "enabled", False)):
            startup_call("molecule_view.render_full_quality", view._render)
    else:
        startup_call("molecule_view.build_bonds", view._build_bonds, bond_count=bond_count)
        startup_call("molecule_view.build_crystal_cell", view._build_crystal_cell)
        startup_call("molecule_view.build_crystal_overlays", view._build_crystal_overlays)
        startup_call("molecule_view.build_atoms", view._build_atoms, atom_count=atom_count)
        _build_post_visual_details(view)
        view._sync_scene_layers()
        view._record_full_geometry_refresh_signature()
        _prepare_camera(view, reset_camera=reset_camera)
        startup_call("molecule_view.render", view._render)
        if initial_visual:
            startup_mark("first_atoms_visible", atom_count=atom_count, bond_count=bond_count)
            startup_mark("first_bonds_visible", atom_count=atom_count, bond_count=bond_count)
            startup_mark("first_visual_commit", atom_count=atom_count, bond_count=bond_count, staged=False)
            metadata["_molevia_first_visual_committed"] = True

    policy = getattr(view, "_large_scene_lod_policy", None)
    full_quality = not bool(getattr(policy, "enabled", False))
    if full_quality and not bool(metadata.get("_molevia_full_quality_ready")):
        metadata["_molevia_full_quality_ready"] = True
        startup_mark("full_quality_ready", atom_count=atom_count, bond_count=bond_count)


__all__ = ["build_scene_with_first_visual_staging"]
