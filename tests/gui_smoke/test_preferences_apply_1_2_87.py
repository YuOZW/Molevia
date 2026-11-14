from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets

from molecule_editor.core.preferences import CrystalDisplayPreferences, MoleviaPreferences, VisualPreferences
from molecule_editor.gui.preferences.dialog import PreferencesDialog


def _app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _page(dialog: PreferencesDialog, page_id: str):
    return next(page for page in dialog.pages if page.page_id == page_id)


def test_preferences_dialog_apply_preserves_hidden_fields_and_applies_visible_values() -> None:
    _app()
    initial = MoleviaPreferences(
        visual=VisualPreferences(auto_bond_order_inference="off", rotation_sensitivity=4.0, wheel_zoom_factor=1.055),
        crystal_display=CrystalDisplayPreferences(
            interaction_dock_visible=True,
            interaction_dock_area="left",
            interaction_dock_width=777,
            interaction_dock_preset="custom",
            interaction_dock_show_labels=False,
        ),
    )
    applied = []
    dialog = PreferencesDialog(initial, apply_callback=applied.append)
    try:
        visual = _page(dialog, "visual")
        crystal = _page(dialog, "crystal_display")
        visual.rotation.setValue(5.5)
        visual.zoom.setValue(1.25)
        crystal.xrd.setValue(0.71073)
        assert dialog.apply_changes() is True

        result = applied[-1]
        assert result.visual.rotation_sensitivity == pytest.approx(5.5)
        assert result.visual.wheel_zoom_factor == pytest.approx(1.25)
        assert result.visual.auto_bond_order_inference == "off"
        assert result.crystal_display.xrd_wavelength == pytest.approx(0.71073)
        assert result.crystal_display.interaction_dock_visible is True
        assert result.crystal_display.interaction_dock_area == "left"
        assert result.crystal_display.interaction_dock_width == 777
        assert result.crystal_display.interaction_dock_preset == "custom"
        assert result.crystal_display.interaction_dock_show_labels is False
    finally:
        dialog.close()
        dialog.deleteLater()


def test_preferences_dialog_cancel_does_not_call_apply_callback() -> None:
    _app()
    applied = []
    dialog = PreferencesDialog(MoleviaPreferences(), apply_callback=applied.append)
    try:
        visual = _page(dialog, "visual")
        visual.rotation.setValue(7.0)
        dialog.reject()
        assert applied == []
    finally:
        dialog.deleteLater()
