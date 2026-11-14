from __future__ import annotations


def test_clear_structure_specific_vector_overlays_clears_force_and_dipole_without_render() -> None:
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    view = VTKMoleculeView.__new__(VTKMoleculeView)
    force_actor = object()
    dipole_actor = object()
    removed: list[object] = []
    calls: list[str] = []

    class _Renderer:
        def RemoveActor(self, actor: object) -> None:  # noqa: N802 - VTK API spelling
            removed.append(actor)

    view.renderer = _Renderer()
    view.force_arrow_actor = force_actor
    view.force_vectors = [(1.0, 0.0, 0.0)]
    view.force_arrows_visible = True
    view.dipole_arrow_actor = dipole_actor
    view.dipole_vector = (0.0, 1.0, 0.0)
    view.dipole_arrow_visible = True
    view._sync_scene_layers = lambda: calls.append("sync")
    view._render = lambda: calls.append("render")

    view.clear_structure_specific_vector_overlays(render=False)

    assert view.force_arrow_actor is None
    assert view.force_vectors is None
    assert view.force_arrows_visible is False
    assert view.dipole_arrow_actor is None
    assert view.dipole_vector is None
    assert view.dipole_arrow_visible is False
    assert removed == [force_actor, dipole_actor]
    assert calls == ["sync"]
