from __future__ import annotations

from pathlib import Path

import numpy as np

from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.packing import build_display_molecule, build_selected_molecular_environment


def _identity() -> SymmetryOperation:
    return SymmetryOperation(1, np.eye(3), np.zeros(3), "x,y,z")


def test_large_packing_uses_direct_symmetry_expansion_without_candidate_limit() -> None:
    sites = [CrystalSite(f"C{i}", "C", np.asarray([(i % 10) / 20.0, 0.2, 0.3], dtype=float)) for i in range(1200)]
    crystal = CrystalStructure(
        name="large_asu",
        path="",
        cell=UnitCell.from_parameters(20.0, 20.0, 20.0, 90.0, 90.0, 90.0),
        sites_asym=sites,
        symmetry_ops=[_identity(), SymmetryOperation(2, np.eye(3), np.asarray([0.5, 0.0, 0.0], dtype=float), "x+1/2,y,z")],
    )

    mol = build_display_molecule(crystal, "packing_1x1x1")

    assert len(mol.atoms) == 2400
    assert mol.metadata["crystal_display_mode"] == "packing_1x1x1"


def test_selected_environment_uses_direct_asu_images_without_search_atom_error() -> None:
    crystal = CrystalStructure(
        name="env",
        path="",
        cell=UnitCell.from_parameters(10.0, 10.0, 10.0, 90.0, 90.0, 90.0),
        sites_asym=[CrystalSite("C1", "C", np.asarray([0.1, 0.1, 0.1], dtype=float))],
        symmetry_ops=[_identity(), SymmetryOperation(2, np.eye(3), np.asarray([0.2, 0.0, 0.0], dtype=float), "x+0.2,y,z")],
    )
    source = build_display_molecule(crystal, "packing_1x1x1")

    env = build_selected_molecular_environment(source, [0], radius=3.0)

    assert env.atoms
    assert env.metadata["crystal_display_mode"] == "selected_environment"


def test_crystal_action_source_contains_miller_toggle_and_disorder_candidates() -> None:
    text = Path("molecule_editor/gui/main_window_crystal_actions.py").read_text(encoding="utf-8")
    disorder = Path("molecule_editor/gui/crystal/disorder_dialogs.py").read_text(encoding="utf-8")
    main = Path("molecule_editor/gui/main_window.py").read_text(encoding="utf-8")

    assert "_set_crystal_miller_plane_visible" in text
    assert "toggle_crystal_miller_plane_overlay" in text
    assert "setCheckable(True)" in main
    assert "disorder_group" in disorder and "QListWidget" in disorder
    assert "selectedItems()" in disorder


def test_xrd_source_uses_plot_dialog_and_text_button() -> None:
    text = Path("molecule_editor/gui/crystal/analysis_dialogs.py").read_text(encoding="utf-8")

    assert "PlotDialog" in text
    assert "テキスト表示" in text
    assert "powder_xrd_report_text" in text
    assert "show_points=False" in text
    assert "point_selection_enabled=False" in text


def test_adp_overlay_replaces_and_restores_spherical_atoms(monkeypatch) -> None:
    from molecule_editor.core.molecule_io import read_cif
    from molecule_editor.gui.molecule_view import VTKMoleculeView
    from tests.qt_test_utils import make_qt_app

    monkeypatch.setenv("MOLEVIA_DISABLE_VTK_RENDER", "1")
    app = make_qt_app(require_vtk=True)
    molecule = read_cif(str(Path(__file__).parent / "fixtures" / "crystal" / "disorder_adp.cif"))
    view = VTKMoleculeView()
    try:
        view.set_molecule(molecule)
        assert view.atom_actor.GetVisibility()

        view.set_crystal_ellipsoid_visible(True)
        view.settle_crystal_figure_rendering()
        assert not view.atom_actor.GetVisibility()
        ellipsoid = next(
            actor for actor in view._crystal_overlay_category_actors["ellipsoid"]
            if "anisotropic" in getattr(actor, "adp_display_status", ())
        )
        assert view.renderer.HasViewProp(ellipsoid)
        assert ellipsoid.GetVisibility()

        view.set_crystal_ellipsoid_visible(False)
        view.settle_crystal_figure_rendering()
        assert view.atom_actor.GetVisibility()
        assert not view.renderer.HasViewProp(ellipsoid)
    finally:
        view.close()
        app.processEvents()
