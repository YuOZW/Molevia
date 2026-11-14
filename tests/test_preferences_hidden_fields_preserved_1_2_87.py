from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest

from molecule_editor.core.preferences import CrystalDisplayPreferences, VisualPreferences

ROOT = Path(__file__).resolve().parents[1]


def test_preferences_pages_use_loaded_snapshot_for_hidden_fields() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "preferences" / "pages.py").read_text(encoding="utf-8")
    assert 'self._source = value' in source
    assert 'self._source = v' in source
    assert 'return replace(\n            self._source,' in source
    assert '"conservative",str(self.camera.currentData())' not in source


def _qt_app():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtWidgets
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_visual_page_preserves_hidden_auto_bond_order_inference() -> None:
    _qt_app()
    from molecule_editor.gui.preferences.pages import VisualPage

    original = VisualPreferences(auto_bond_order_inference="off", rotation_sensitivity=4.0)
    page = VisualPage(original)
    changes: list[bool] = []
    page.changed.connect(lambda: changes.append(True))
    try:
        page.rotation.setValue(5.25)
        result = page.value()
        assert changes == [True]
        assert result.rotation_sensitivity == 5.25
        assert result.auto_bond_order_inference == "off"
    finally:
        page.deleteLater()


def test_crystal_page_preserves_hidden_interaction_dock_fields() -> None:
    _qt_app()
    from molecule_editor.gui.preferences.pages import CrystalPage

    original = CrystalDisplayPreferences(
        interaction_dock_visible=True,
        interaction_dock_area="left",
        interaction_dock_width=777,
        interaction_dock_preset="custom",
        interaction_dock_show_labels=False,
    )
    page = CrystalPage(original)
    try:
        page.xrd.setValue(0.71073)
        result = page.value()
        assert result.xrd_wavelength == pytest.approx(0.71073)
        assert result.interaction_dock_visible is True
        assert result.interaction_dock_area == "left"
        assert result.interaction_dock_width == 777
        assert result.interaction_dock_preset == "custom"
        assert result.interaction_dock_show_labels is False
    finally:
        page.deleteLater()


def test_crystal_page_uses_only_supported_adp_and_packing_choices() -> None:
    _qt_app()
    from molecule_editor.config.constants import ADP_PROBABILITIES, ADP_STYLES, CRYSTAL_PERSISTENT_PACKING_MODES
    from molecule_editor.gui.preferences.pages import CrystalPage

    page = CrystalPage(CrystalDisplayPreferences(adp_style="translucent"))
    try:
        assert tuple(page.adp.itemData(i) for i in range(page.adp.count())) == ADP_PROBABILITIES
        assert tuple(page.adp_style.itemData(i) for i in range(page.adp_style.count())) == ADP_STYLES
        assert tuple(page.packing.itemData(i) for i in range(page.packing.count())) == CRYSTAL_PERSISTENT_PACKING_MODES
        assert page.adp_style.currentData() == "translucent"
    finally:
        page.deleteLater()
