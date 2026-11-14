from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_orbital_analysis_has_common_settings_dirty_progress_reset_contract() -> None:
    text = (ROOT / "molecule_editor/gui/orbital_analysis_dialog.py").read_text(encoding="utf-8")
    assert "def _mark_settings_dirty" in text
    assert 'self._set_operation_progress(0, "設定が変更されました")' in text
    assert "if self._operation_active:" in text
    assert "self._settings_dirty_during_operation = True" in text


def test_all_user_visible_orbital_settings_feed_the_dirty_handler() -> None:
    text = (ROOT / "molecule_editor/gui/orbital_analysis_dialog.py").read_text(encoding="utf-8")
    required_controls = (
        "mode_combo",
        "data_kind_combo",
        "quality_combo",
        "iso_control",
        "opacity_control",
        "grid_spacing_control",
        "padding_control",
        "max_points_control",
    )
    for control in required_controls:
        assert f"self.{control}" in text
    assert "self.mode_combo.currentIndexChanged.connect(self._mark_settings_dirty)" in text
    assert "self.quality_combo.currentIndexChanged.connect(self._mark_settings_dirty)" in text
    assert "self.opacity_control.valueChanged.connect(self._mark_settings_dirty)" in text
    assert "self.grid_spacing_control.valueChanged.connect(self._mark_settings_dirty)" in text
    assert "self.padding_control.valueChanged.connect(self._mark_settings_dirty)" in text
    assert "self.max_points_control.valueChanged.connect(self._mark_settings_dirty)" in text
    assert "self._mark_settings_dirty()" in text  # data-kind/isovalue/table selection paths


def test_orbital_selection_change_marks_render_settings_dirty() -> None:
    text = (ROOT / "molecule_editor/gui/orbital_analysis_dialog.py").read_text(encoding="utf-8")
    start = text.index("def _table_selection_changed")
    end = text.index("def _on_isovalue_changed", start)
    section = text[start:end]
    assert "self._mark_settings_dirty()" in section


def test_operation_completion_preserves_100_percent_unless_settings_changed_during_operation() -> None:
    text = (ROOT / "molecule_editor/gui/orbital_analysis_dialog.py").read_text(encoding="utf-8")
    start = text.index("def _finish_operation")
    end = text.index("def _emit_draw_requested", start)
    section = text[start:end]
    assert 'self._set_operation_progress(100, text)' in section
    assert "self._settings_dirty_during_operation" in section
    assert 'self._set_operation_progress(0, "設定が変更されました")' in section
