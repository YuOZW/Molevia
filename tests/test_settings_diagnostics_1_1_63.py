from __future__ import annotations

import pytest

from tests.qt_test_utils import make_qt_app

from molecule_editor.config.app_settings import AppSettings
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.settings import DisplayGeometryCache, DisplayGeometryCacheKey, GlobalRuntimeSettings, SettingScope, SettingsResolver, SettingsWriter, StructureSettingsProfile
from molecule_editor.settings.diagnostics import display_geometry_cache_diagnostics_text, settings_diagnostics_text
from molecule_editor.settings.dirty import mark_molecule_dirty


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _molecule(name: str = "diagnostic-mol") -> Molecule:
    return Molecule(name=name, path="", atoms=[Atom("C", 0.0, 0.0, 0.0)], metadata={})


def _cache_key(source: str, mode: str) -> DisplayGeometryCacheKey:
    return DisplayGeometryCacheKey(
        source_structure_id=source,
        structure_revision=0,
        crystal_display_mode=mode,
        packing_range=((0, 1), (0, 1), (0, 1)),
        raw_asu_symmetry=False,
        molecule_preserving_packing=True,
    )


def test_settings_diagnostics_text_reports_effective_scopes_profiles_and_dirty_categories() -> None:
    app_settings = AppSettings(default_color_mode="Default", default_style_mode="Flat")
    runtime = GlobalRuntimeSettings.from_app_settings(app_settings)
    runtime.set("visual.color_mode", "Monochrome")
    runtime.set("analysis.void_grid", 48)
    resolver = SettingsResolver(app_settings, runtime)
    writer = SettingsWriter(app_settings, runtime)
    mol = _molecule()

    writer.enable_structure_override_from_runtime(mol, "visual", preserve_existing=False)
    writer.write("visual.style_mode", "Glass", target="structure", molecule=mol)
    mark_molecule_dirty(mol, {"material", "analysis_void"})

    text = settings_diagnostics_text(app_settings=app_settings, runtime_settings=runtime, resolver=resolver, molecule=mol)

    assert "Molevia settings diagnostics" in text
    assert "Active structure: diagnostic-mol" in text
    assert "visual: scope=structure" in text
    assert "analysis: scope=runtime" in text
    assert "visual.color_mode = 'Monochrome'" in text
    assert "visual.style_mode = 'Glass'" in text
    assert "Runtime settings" in text
    assert "analysis.void_grid = 48" in text
    assert "Persistent settings" in text
    assert "visual.color_mode = 'Default'" in text
    assert "Structure override keys" in text
    assert "settings_dirty_categories" in text
    assert "analysis_void" in text
    assert "material" in text


def test_settings_diagnostics_text_does_not_create_structure_settings_for_runtime_scope() -> None:
    app_settings = AppSettings()
    runtime = GlobalRuntimeSettings.from_app_settings(app_settings)
    resolver = SettingsResolver(app_settings, runtime)
    mol = _molecule("runtime-only")

    text = settings_diagnostics_text(app_settings=app_settings, runtime_settings=runtime, resolver=resolver, molecule=mol)

    assert "Active structure: runtime-only" in text
    assert "Structure override keys: none" in text
    assert "structure_settings" not in mol.metadata
    assert "settings_scope" not in mol.metadata


def test_display_geometry_cache_diagnostics_text_handles_empty_multiple_entries_and_eviction() -> None:
    cache = DisplayGeometryCache(max_entries=2, max_entries_per_source=None, max_estimated_bytes=None)
    empty_text = display_geometry_cache_diagnostics_text(cache)
    assert "DisplayGeometry cache diagnostics" in empty_text
    assert "entries: 0" in empty_text
    assert "entry keys: none" in empty_text

    k1 = _cache_key("source-a", "packing_1x1x1")
    k2 = _cache_key("source-b", "packing_2x2x2")
    k3 = _cache_key("source-c", "packing_3x3x3")
    cache.put(k1, _molecule("a"))
    cache.put(k2, _molecule("b"))
    assert cache.get(k1) is not None
    cache.put(k3, _molecule("c"))

    text = display_geometry_cache_diagnostics_text(cache)

    assert "entries: 2" in text
    assert "hits: 1" in text
    assert "evictions: 1" in text
    assert "source-a" in text
    assert "source-c" in text
    assert "source-b" not in text


def test_main_window_help_actions_open_settings_and_cache_diagnostics(qt_app, monkeypatch: pytest.MonkeyPatch) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    captured: list[tuple[str, str]] = []
    monkeypatch.setattr(win, "_show_text_dialog", lambda title, text: captured.append((title, text)))
    try:
        mol = _molecule("gui-diagnostic")
        win._add_molecule(mol, activate=True)

        assert win.settings_diagnostics_action.text() == "設定診断"
        assert win.display_geometry_cache_status_action.text() == "DisplayGeometry cache 状態"

        win.show_settings_diagnostics()
        win.show_display_geometry_cache_status()

        titles = [title for title, _text in captured]
        assert "設定診断" in titles
        assert "DisplayGeometry cache 状態" in titles
        assert any("Active structure: gui-diagnostic" in text for _title, text in captured)
        assert any("DisplayGeometry cache diagnostics" in text for _title, text in captured)
    finally:
        win.close()
