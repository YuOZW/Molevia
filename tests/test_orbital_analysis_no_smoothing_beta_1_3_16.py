from __future__ import annotations

from pathlib import Path

from molecule_editor.core.mo_grid_cache import mo_grid_options_from_draw_settings
from molecule_editor.core.mo_surface_policy import DIRECT_PIPELINE, mo_mesh_smoothing_options, resolve_mo_surface_pipeline

ROOT = Path(__file__).resolve().parents[1]


def test_orbital_analysis_dialog_no_longer_exposes_smoothing_or_interpolation_controls() -> None:
    text = (ROOT / "molecule_editor/gui/orbital_analysis_dialog.py").read_text(encoding="utf-8")
    assert "平滑表示を有効にする" not in text
    assert "補完/保存用グリッドの詳細設定" not in text
    assert "interpolation_checkbox" not in text
    assert "interpolation_method_combo" not in text
    assert "interp_spacing_control" not in text
    assert "interp_max_points_control" not in text
    assert '"interpolation_enabled"' not in text
    assert '"interpolation_method"' not in text
    assert '"interpolation_factor"' not in text


def test_mo_surface_policy_is_direct_and_deprecated_smoothing_payload_is_ignored(monkeypatch) -> None:
    monkeypatch.delenv("MOLEVIA_MO_SURFACE_PIPELINE", raising=False)
    assert resolve_mo_surface_pipeline() == DIRECT_PIPELINE
    options = mo_mesh_smoothing_options(
        {
            "quality": "High",
            "interpolation_enabled": True,
            "interpolation_factor": 4,
            "interpolation_method": "cubic_smooth",
        }
    )
    assert options.enabled is False


def test_interactive_mo_grid_ignores_deprecated_interpolation_payload(monkeypatch) -> None:
    monkeypatch.delenv("MOLEVIA_MO_SURFACE_PIPELINE", raising=False)
    baseline = mo_grid_options_from_draw_settings(
        {"grid_spacing": 0.35, "padding": 3.0, "max_axis_points": 72}
    )
    legacy_payload = mo_grid_options_from_draw_settings(
        {
            "grid_spacing": 0.35,
            "padding": 3.0,
            "max_axis_points": 72,
            "interpolation_enabled": True,
            "interpolation_factor": 4,
            "interpolation_method": "cubic_smooth",
            "interpolation_grid_spacing": 0.05,
            "interpolation_max_axis_points": 240,
        }
    )
    assert baseline == legacy_payload
    assert baseline["interpolation_enabled"] is False
    assert baseline["interpolation_factor"] == 1


def test_mo_render_path_does_not_install_mesh_smoothing() -> None:
    main_text = (ROOT / "molecule_editor/gui/main_window_mo_analysis.py").read_text(encoding="utf-8")
    orbital_text = (ROOT / "molecule_editor/rendering/orbitals.py").read_text(encoding="utf-8")
    pipeline_text = (ROOT / "molecule_editor/rendering/orbital_isosurface.py").read_text(encoding="utf-8")
    assert "mo_mesh_smoothing_options" not in main_text
    assert "mesh_smoothing=" not in main_text
    assert "vtkWindowedSincPolyDataFilter" not in pipeline_text
    assert "vtkPolyDataNormals" not in pipeline_text
    assert "mesh_smoothing" not in orbital_text
