from dataclasses import replace

from molecule_editor.core.preferences import CrystalDisplayPreferences, MoleviaPreferences, VisualPreferences
from molecule_editor.settings.persistent_profile import PersistentSettingsProfile
from molecule_editor.settings.registry import DEFAULT_SETTINGS_REGISTRY
from molecule_editor.settings.resolver import SettingsResolver
from molecule_editor.settings.runtime_profile import GlobalRuntimeSettings
from molecule_editor.settings.writer import SettingsWriter
from molecule_editor.settings.scopes import SettingsWriteTarget


def _prefs():
    return MoleviaPreferences(
        visual=VisualPreferences(atom_label_mode="element", color_mode="Monochrome", camera_projection_mode="Orthographic"),
        crystal_display=CrystalDisplayPreferences(adp_probability=90, adp_style="wireframe", xrd_wavelength=0.71073, void_probe_radius=1.45),
    ).normalized()


def test_persistent_profile_reads_values_added_after_legacy_app_settings_schema():
    profile = PersistentSettingsProfile(_prefs(), DEFAULT_SETTINGS_REGISTRY)
    assert profile.get("visual.atom_label_mode") == "element"
    assert profile.get("crystal_overlay.ellipsoid_probability") == 90
    assert profile.get("crystal_overlay.ellipsoid_style") == "wireframe"
    assert profile.get("analysis.xrd_wavelength") == 0.71073
    assert profile.get("analysis.void_probe_radius") == 1.45
    assert profile.get("camera.projection_mode") == "Orthographic"


def test_scoped_writer_updates_canonical_preferences_without_structure_layer():
    prefs = _prefs()
    runtime = GlobalRuntimeSettings.from_preferences(prefs)
    writer = SettingsWriter(prefs, runtime)
    updated = writer.write("visual.atom_label_mode", "index", target=SettingsWriteTarget.PERSISTENT)
    assert updated == "index"
    assert writer.preferences.visual.atom_label_mode == "index"
    assert runtime.get("visual.atom_label_mode") == "element"


def test_resolver_uses_canonical_preferences_as_persistent_fallback():
    prefs = _prefs()
    runtime = GlobalRuntimeSettings(values={})
    resolver = SettingsResolver(prefs, runtime)
    assert resolver.resolve("visual.atom_label_mode") == "element"
    assert resolver.resolve("analysis.xrd_wavelength") == 0.71073
