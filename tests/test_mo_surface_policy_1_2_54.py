from __future__ import annotations

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.mo_grid_cache import build_mo_grid_cache_key, mo_grid_options_from_draw_settings
from molecule_editor.core.mo_surface_policy import DIRECT_PIPELINE, mo_mesh_smoothing_options, resolve_mo_surface_pipeline


def _molecule() -> Molecule:
    mol = Molecule(name="water", path="", atoms=[Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.9, 0.0, 0.0)])
    mol.metadata["fchk"] = {"basis_revision": 1, "mo_coefficients_revision": 2}
    return mol


def _settings(**changes):
    values = {
        "quality": "Medium",
        "grid_spacing": 0.35,
        "padding": 3.0,
        "max_axis_points": 72,
        "interpolation_enabled": True,
        "interpolation_factor": 2,
        "interpolation_method": "cubic",
        "interpolation_grid_spacing": 0.20,
        "interpolation_max_axis_points": 128,
    }
    values.update(changes)
    return values


def test_beta_1_3_16_surface_policy_is_direct_and_smoothing_is_disabled(monkeypatch) -> None:
    monkeypatch.delenv("MOLEVIA_MO_SURFACE_PIPELINE", raising=False)
    assert resolve_mo_surface_pipeline() == DIRECT_PIPELINE
    assert mo_mesh_smoothing_options(_settings()).enabled is False


def test_deprecated_interpolation_display_payload_does_not_change_grid_cache_key(monkeypatch) -> None:
    monkeypatch.delenv("MOLEVIA_MO_SURFACE_PIPELINE", raising=False)
    mol = _molecule()
    orbital = {"index": 5, "spin": "Alpha", "coefficient_field": "Alpha MO coefficients"}

    first = mo_grid_options_from_draw_settings(_settings())
    second = mo_grid_options_from_draw_settings(
        _settings(
            interpolation_enabled=False,
            interpolation_factor=1,
            interpolation_method="linear",
            interpolation_grid_spacing=0.10,
            interpolation_max_axis_points=220,
        )
    )

    assert first["interpolation_enabled"] is False
    assert first["interpolation_factor"] == 1
    assert first["interpolation_grid_spacing"] is None
    assert first["interpolation_max_axis_points"] is None
    assert first == second
    assert build_mo_grid_cache_key(mol, orbital, first) == build_mo_grid_cache_key(mol, orbital, second)


def test_legacy_surface_pipeline_environment_selector_is_ignored(monkeypatch) -> None:
    monkeypatch.setenv("MOLEVIA_MO_SURFACE_PIPELINE", "legacy")
    assert resolve_mo_surface_pipeline() == DIRECT_PIPELINE
    options = mo_grid_options_from_draw_settings(_settings())
    assert options["interpolation_enabled"] is False
    assert options["interpolation_factor"] == 1
    assert mo_mesh_smoothing_options(_settings()).enabled is False


def test_main_window_commits_direct_surface_policy_and_view_delegates_rendering() -> None:
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    main_text = (root / "molecule_editor" / "gui" / "main_window_mo_analysis.py").read_text(encoding="utf-8")
    view_text = (root / "molecule_editor" / "gui" / "molecule_view.py").read_text(encoding="utf-8")
    assert 'perf_event("mo.surface_policy", pipeline="direct")' in main_text
    assert "mo_mesh_smoothing_options" not in main_text
    assert "make_cube_contour_actors_for_cube" in view_text
