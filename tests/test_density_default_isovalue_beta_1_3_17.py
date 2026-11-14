from __future__ import annotations

from pathlib import Path

from molecule_editor.core.orbital_display_defaults import (
    DEFAULT_ISOVALUE_BY_DATA_KIND,
    QUALITY_PRESETS,
    RECOMMENDED_ELECTRON_DENSITY_ISOVALUE,
)

ROOT = Path(__file__).resolve().parents[1]


def test_electron_density_uses_recommended_physical_default() -> None:
    assert RECOMMENDED_ELECTRON_DENSITY_ISOVALUE == 0.001
    assert DEFAULT_ISOVALUE_BY_DATA_KIND["electron_density"] == 0.001
    assert DEFAULT_ISOVALUE_BY_DATA_KIND["molecular_orbital"] == 0.020
    assert DEFAULT_ISOVALUE_BY_DATA_KIND["spin_density"] == 0.005


def test_quality_presets_change_sampling_resolution_not_density_domain_padding() -> None:
    assert QUALITY_PRESETS["High"]["padding"] == 3.0
    assert QUALITY_PRESETS["Medium"]["padding"] == 3.0
    assert QUALITY_PRESETS["Low"]["padding"] == 3.0
    assert QUALITY_PRESETS["High"]["grid_spacing"] < QUALITY_PRESETS["Medium"]["grid_spacing"] < QUALITY_PRESETS["Low"]["grid_spacing"]


def test_generic_volume_isovalue_no_longer_overwrites_density_specific_defaults() -> None:
    text = (ROOT / "molecule_editor/gui/main_window_mo_analysis.py").read_text(encoding="utf-8")
    assert 'dialog._isovalue_by_kind = {key: default_iso for key in dialog._isovalue_by_kind}' not in text
    assert 'dialog._isovalue_by_kind["molecular_orbital"] = default_iso' in text


def test_density_isovalue_tooltip_identifies_physical_units_and_fallback_semantics() -> None:
    text = (ROOT / "molecule_editor/gui/orbital_analysis_dialog.py").read_text(encoding="utf-8")
    assert "e/bohr" in text
    assert "fallback" in text
    assert "0.001" in text
