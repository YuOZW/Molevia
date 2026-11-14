from __future__ import annotations

from dataclasses import replace

from molecule_editor.config.constants import (
    ADP_PROBABILITIES,
    ADP_STYLES,
    CRYSTAL_PERSISTENT_PACKING_MODES,
    CRYSTAL_VIEW_LABELS,
)
from molecule_editor.core.preferences import CrystalDisplayPreferences, MoleviaPreferences
from molecule_editor.settings.registry import create_default_settings_registry


def test_adp_probability_normalizes_to_runtime_supported_values() -> None:
    assert MoleviaPreferences(crystal_display=CrystalDisplayPreferences(adp_probability=42)).normalized().crystal_display.adp_probability == 50
    assert MoleviaPreferences(crystal_display=CrystalDisplayPreferences(adp_probability=20)).normalized().crystal_display.adp_probability == 10
    assert MoleviaPreferences(crystal_display=CrystalDisplayPreferences(adp_probability=95)).normalized().crystal_display.adp_probability == 95


def test_adp_style_normalizes_to_runtime_supported_values_and_aliases() -> None:
    assert MoleviaPreferences(crystal_display=CrystalDisplayPreferences(adp_style="translucent")).normalized().crystal_display.adp_style == "translucent"
    assert MoleviaPreferences(crystal_display=CrystalDisplayPreferences(adp_style="transparent")).normalized().crystal_display.adp_style == "translucent"
    assert MoleviaPreferences(crystal_display=CrystalDisplayPreferences(adp_style="bogus")).normalized().crystal_display.adp_style == "solid"


def test_packing_mode_rejects_invalid_persistent_values() -> None:
    invalid = MoleviaPreferences(crystal_display=CrystalDisplayPreferences(default_packing_mode="foobar")).normalized()
    assert invalid.crystal_display.default_packing_mode == "asymmetric"
    for mode in CRYSTAL_PERSISTENT_PACKING_MODES:
        prefs = MoleviaPreferences(crystal_display=CrystalDisplayPreferences(default_packing_mode=mode)).normalized()
        assert prefs.crystal_display.default_packing_mode == mode


def test_persistent_crystal_choices_share_runtime_sources_of_truth() -> None:
    assert CRYSTAL_PERSISTENT_PACKING_MODES == tuple(CRYSTAL_VIEW_LABELS)
    registry = create_default_settings_registry()
    probability = registry.get("crystal_overlay.ellipsoid_probability")
    style = registry.get("crystal_overlay.ellipsoid_style")
    assert probability.allowed_values == ADP_PROBABILITIES
    assert style.allowed_values == ADP_STYLES
