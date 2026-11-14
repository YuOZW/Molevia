from __future__ import annotations

import pytest

PySide6 = pytest.importorskip("PySide6")
from PySide6 import QtWidgets

from molecule_editor.gui.calculation_browser.tool_area_state import (
    set_checked_if_changed,
    set_combo_current_data_if_changed,
    set_enabled_if_changed,
    set_line_text_if_changed,
    set_spin_value_if_changed,
    set_text_if_changed,
)


def _app() -> QtWidgets.QApplication:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app  # type: ignore[return-value]


class _Owner:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    def _tool_view_count(self, metric: str, amount: int = 1, **_metadata) -> None:  # noqa: ANN001
        self.counts[metric] = self.counts.get(metric, 0) + int(amount)


def test_tool_view_state_helpers_skip_noop_widget_updates() -> None:
    _app()
    owner = _Owner()

    label = QtWidgets.QLabel("same")
    assert set_text_if_changed(label, "same", owner=owner) is False
    assert label.text() == "same"
    assert set_text_if_changed(label, "changed", owner=owner) is True
    assert label.text() == "changed"

    box = QtWidgets.QCheckBox()
    box.setChecked(True)
    assert set_checked_if_changed(box, True, owner=owner) is False
    assert set_checked_if_changed(box, False, owner=owner) is True
    assert box.isChecked() is False

    combo = QtWidgets.QComboBox()
    combo.addItem("A", "a")
    combo.addItem("B", "b")
    combo.setCurrentIndex(1)
    assert set_combo_current_data_if_changed(combo, "b", owner=owner) is False
    assert set_combo_current_data_if_changed(combo, "a", owner=owner) is True
    assert combo.currentData() == "a"

    spin = QtWidgets.QSpinBox()
    spin.setValue(3)
    assert set_spin_value_if_changed(spin, 3, owner=owner) is False
    assert set_spin_value_if_changed(spin, 4, owner=owner) is True
    assert spin.value() == 4

    edit = QtWidgets.QLineEdit("x")
    assert set_line_text_if_changed(edit, "x", owner=owner) is False
    assert set_line_text_if_changed(edit, "y", owner=owner) is True
    assert edit.text() == "y"

    assert set_enabled_if_changed(edit, True, owner=owner) is False
    assert set_enabled_if_changed(edit, False, owner=owner) is True
    assert edit.isEnabled() is False

    assert owner.counts.get("state_sync_skipped", 0) >= 6
    assert owner.counts.get("state_sync_applied", 0) >= 6
