from __future__ import annotations

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.rendering.geometry_update import geometry_refresh_signature


def _mol(name: str, *, source_format: str = "gaussian_log") -> Molecule:
    mol = Molecule(
        name=name,
        path=f"/{name}",
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.2, 0.0, 0.0)],
        bonds=[Bond(0, 1, 1)],
        source_format=source_format,
    )
    return mol


class _Renderer:
    def __init__(self) -> None:
        self.removed: list[object] = []

    def RemoveActor(self, actor: object) -> None:  # noqa: N802 - VTK API spelling
        self.removed.append(actor)


def _prime_view(old: Molecule):
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    view = VTKMoleculeView.__new__(VTKMoleculeView)
    view.molecule = old
    view.selected_atoms = [0]
    view.display_mode = "Ball-and-stick"
    view.color_mode = "Default"
    view.style_mode = "Default"
    view.bond_order_display_mode = "Single"
    view.atom_label_mode = "none"
    view.outline_emphasis_enabled = False
    view.crystal_ellipsoid_visible = False
    view.force_arrows_visible = True
    view.force_vectors = [(0.1, 0.0, 0.0), (0.0, 0.2, 0.0)]
    view.force_arrow_actor = object()
    view.dipole_arrow_visible = False
    view.dipole_vector = None
    view.dipole_arrow_actor = None
    view.renderer = _Renderer()
    view._geometry_refresh_signature = geometry_refresh_signature(
        old,
        display_mode=view.display_mode,
        color_mode=view.color_mode,
        style_mode=view.style_mode,
        bond_order_display_mode=view.bond_order_display_mode,
        atom_label_mode=view.atom_label_mode,
        outline_emphasis_enabled=view.outline_emphasis_enabled,
        crystal_ellipsoid_visible=view.crystal_ellipsoid_visible,
        force_arrows_visible=True,
        dipole_arrow_visible=False,
    )
    return view, VTKMoleculeView


def test_set_molecule_clears_stale_force_arrows_before_fchk_display() -> None:
    old = _mol("opt-step.log")
    old.metadata["job_type"] = "構造最適化"
    old.metadata["forces_hartree_per_bohr"] = [(0.1, 0.0, 0.0), (0.0, 0.2, 0.0)]
    fchk = _mol("result.fchk", source_format="fchk")
    assert "forces_hartree_per_bohr" not in fchk.metadata
    view, cls = _prime_view(old)
    force_actor = view.force_arrow_actor
    calls: list[tuple[str, object]] = []

    view.set_camera_projection_mode = lambda mode, *, render=True: calls.append(("projection", (mode, render)))
    view.refresh_geometry_only = lambda *, render=True, source="": calls.append(("geometry", (render, source))) or True
    view.refresh_scene = lambda reset_camera=False: calls.append(("full", reset_camera))
    view._sync_scene_layers = lambda: calls.append(("sync_layers", None))
    view._render = lambda: calls.append(("render", None))
    view._emit_selection_changed_with_reason = lambda reason, *, previous_selection_count=0: calls.append(("selection", (reason, previous_selection_count)))

    cls.set_molecule(view, fchk, reset_camera=False)

    assert view.molecule is fchk
    assert view.force_vectors is None
    assert view.force_arrows_visible is False
    assert view.force_arrow_actor is None
    assert force_actor in view.renderer.removed
    assert ("full", False) in calls
    assert not any(name == "geometry" for name, _payload in calls)
    assert not any(name == "render" for name, _payload in calls)
