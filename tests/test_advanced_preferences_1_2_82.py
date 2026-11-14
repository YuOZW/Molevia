from pathlib import Path

from molecule_editor.core.preferences import MoleviaPreferences

ROOT = Path(__file__).resolve().parents[1]


def test_advanced_preferences_keep_only_user_facing_safe_controls():
    prefs = MoleviaPreferences.from_dict({
        "schema_version": 3,
        "advanced": {"volume_memory_warning_mib": 2048},
        "volume_defaults": {"memory_warning_mib": 2048},
    })
    assert prefs.advanced.volume_memory_warning_mib == 2048
    assert prefs.volume_defaults.memory_warning_mib == 2048
    payload = prefs.to_dict()["advanced"]
    for forbidden in ("worker_count", "lod_threshold", "render_debounce_ms", "cache_threshold", "openmp_threads"):
        assert forbidden not in payload


def test_preferences_ui_has_dedicated_advanced_page_and_state_reset_entry():
    text = (ROOT / "molecule_editor" / "gui" / "preferences" / "pages.py").read_text(encoding="utf-8")
    assert "class AdvancedPage" in text
    assert 'page_id,title,keywords="advanced","詳細"' in text.replace(" ", "")
    assert "保存されたウィンドウ状態をリセット" in text
    assert "診断情報を開く" in text


def test_window_state_helper_does_not_import_vtk_or_numerical_stack():
    text = (ROOT / "molecule_editor" / "gui" / "window_ui_state.py").read_text(encoding="utf-8")
    lowered = text.lower()
    for forbidden in ("\nimport vtk", "\nfrom vtk", "vtkmodules", "\nimport numpy", "\nfrom numpy", "\nimport scipy", "\nfrom scipy", "\nimport rdkit", "\nfrom rdkit"):
        assert forbidden not in lowered
    assert "capture_window_ui_state" in text
    assert "restore_window_ui_state" in text
