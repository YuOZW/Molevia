from __future__ import annotations

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.rendering.geometry_update import geometry_refresh_signature


def _mol(name: str = "ethane", *, order: int = 1, symbol1: str = "C") -> Molecule:
    return Molecule(
        name=name,
        path="",
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom(symbol1, 1.5, 0.0, 0.0)],
        bonds=[Bond(0, 1, order)],
    )


def _prime_view_for_set_molecule(old: Molecule):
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
    view.force_arrows_visible = False
    view.force_vectors = None
    view.dipole_arrow_visible = False
    view.dipole_vector = None
    view._geometry_refresh_signature = geometry_refresh_signature(
        old,
        display_mode=view.display_mode,
        color_mode=view.color_mode,
        style_mode=view.style_mode,
        bond_order_display_mode=view.bond_order_display_mode,
        atom_label_mode=view.atom_label_mode,
        outline_emphasis_enabled=view.outline_emphasis_enabled,
        crystal_ellipsoid_visible=view.crystal_ellipsoid_visible,
        force_arrows_visible=False,
        dipole_arrow_visible=False,
    )
    return view, VTKMoleculeView


def test_set_molecule_uses_geometry_only_for_same_topology_switch(monkeypatch) -> None:
    old = _mol("frame-1")
    new = _mol("frame-2")
    new.atoms[1].set_pos((2.0, 0.25, 0.0))
    view, cls = _prime_view_for_set_molecule(old)
    calls: list[tuple[str, object]] = []

    view.set_camera_projection_mode = lambda mode, *, render=True: calls.append(("projection", (mode, render)))
    view.refresh_geometry_only = lambda *, render=True, source="": calls.append(("geometry", (render, source))) or True
    view.refresh_scene = lambda reset_camera=False: calls.append(("full", reset_camera))
    view._update_zoom_limits = lambda: calls.append(("zoom", None))
    view._render = lambda: calls.append(("render", None))
    view._emit_selection_changed_with_reason = lambda reason, *, previous_selection_count=0: calls.append(("selection", (reason, previous_selection_count)))

    cls.set_molecule(view, new, reset_camera=False)

    assert view.molecule is new
    assert view.selected_atoms == []
    assert ("geometry", (False, "set_molecule_same_topology")) in calls
    assert not any(name == "full" for name, _payload in calls)
    assert calls[-1] == ("selection", ("molecule_switch_cleared_selection", 1))


def test_set_molecule_same_topology_reset_camera_keeps_reset_behavior(monkeypatch) -> None:
    old = _mol("frame-1")
    new = _mol("frame-2")
    new.atoms[1].set_pos((2.0, 0.25, 0.0))
    view, cls = _prime_view_for_set_molecule(old)
    calls: list[tuple[str, object]] = []

    class _Renderer:
        def ResetCamera(self):  # noqa: N802
            calls.append(("reset-camera", None))

    view.renderer = _Renderer()
    view.set_camera_projection_mode = lambda mode, *, render=True: calls.append(("projection", (mode, render)))
    view.refresh_geometry_only = lambda *, render=True, source="": calls.append(("geometry", (render, source))) or True
    view.refresh_scene = lambda reset_camera=False: calls.append(("full", reset_camera))
    view._focus_camera_on_molecule_center = lambda: calls.append(("focus", None))
    view._update_zoom_limits = lambda: calls.append(("zoom", None))
    view._render = lambda: calls.append(("render", None))
    view._emit_selection_changed_with_reason = lambda reason, *, previous_selection_count=0: calls.append(("selection", (reason, previous_selection_count)))

    cls.set_molecule(view, new, reset_camera=True)

    assert ("geometry", (False, "set_molecule_same_topology")) in calls
    assert ("reset-camera", None) in calls
    assert ("focus", None) in calls
    assert not any(name == "full" for name, _payload in calls)


def test_set_molecule_topology_change_falls_back_to_full_refresh(monkeypatch) -> None:
    old = _mol("frame-1")
    new = _mol("frame-2", symbol1="O")
    view, cls = _prime_view_for_set_molecule(old)
    calls: list[tuple[str, object]] = []

    view.set_camera_projection_mode = lambda mode, *, render=True: calls.append(("projection", (mode, render)))
    view.refresh_geometry_only = lambda *, render=True, source="": calls.append(("geometry", (render, source))) or True
    view.refresh_scene = lambda reset_camera=False: calls.append(("full", reset_camera))
    view._emit_selection_changed_with_reason = lambda reason, *, previous_selection_count=0: calls.append(("selection", (reason, previous_selection_count)))

    cls.set_molecule(view, new, reset_camera=True)

    assert view.molecule is new
    assert not any(name == "geometry" for name, _payload in calls)
    assert ("full", True) in calls


def test_set_molecule_geometry_only_failure_falls_back_to_full_refresh(monkeypatch) -> None:
    old = _mol("frame-1")
    new = _mol("frame-2")
    new.atoms[1].set_pos((2.0, 0.25, 0.0))
    view, cls = _prime_view_for_set_molecule(old)
    calls: list[tuple[str, object]] = []

    view.set_camera_projection_mode = lambda mode, *, render=True: calls.append(("projection", (mode, render)))
    view.refresh_geometry_only = lambda *, render=True, source="": calls.append(("geometry", (render, source))) or False
    view.refresh_scene = lambda reset_camera=False: calls.append(("full", reset_camera))
    view._emit_selection_changed_with_reason = lambda reason, *, previous_selection_count=0: calls.append(("selection", (reason, previous_selection_count)))

    cls.set_molecule(view, new, reset_camera=False)

    assert ("geometry", (False, "set_molecule_same_topology")) in calls
    assert ("full", False) in calls
