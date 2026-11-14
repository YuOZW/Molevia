from __future__ import annotations

"""Diff-based state application helpers for calculation-browser tool controls.

These helpers keep the expanded tool view visually identical while avoiding
expensive no-op Qt setter calls during repeated sync passes.  They are tiny and
safe by design: if a getter fails, the setter is allowed to run.
"""

from typing import Any

from PySide6 import QtCore, QtWidgets


def _count(owner: object | None, metric: str, **metadata: Any) -> None:
    if owner is None:
        return
    try:
        counter = getattr(owner, "_tool_view_count", None)
        if callable(counter):
            counter(metric, **metadata)
    except Exception:
        return


def _object_name(widget: QtWidgets.QWidget) -> str:
    try:
        return str(widget.objectName() or widget.__class__.__name__)
    except Exception:
        return widget.__class__.__name__


def set_enabled_if_changed(widget: QtWidgets.QWidget | None, enabled: bool, *, owner: object | None = None) -> bool:
    if widget is None:
        return False
    target = bool(enabled)
    try:
        if bool(widget.isEnabled()) == target:
            _count(owner, "state_sync_skipped", property="enabled", object_name=_object_name(widget))
            return False
        widget.setEnabled(target)
        _count(owner, "state_sync_applied", property="enabled", object_name=_object_name(widget))
        return True
    except RuntimeError:
        return False


def set_text_if_changed(widget: QtWidgets.QWidget | None, text: str, *, owner: object | None = None) -> bool:
    if widget is None or not hasattr(widget, "text") or not hasattr(widget, "setText"):
        return False
    target = str(text)
    try:
        if str(widget.text()) == target:  # type: ignore[attr-defined]
            _count(owner, "state_sync_skipped", property="text", object_name=_object_name(widget))
            return False
        widget.setText(target)  # type: ignore[attr-defined]
        _count(owner, "state_sync_applied", property="text", object_name=_object_name(widget))
        return True
    except RuntimeError:
        return False


def set_property_if_changed(widget: QtWidgets.QWidget | None, name: str, value: Any, *, owner: object | None = None) -> bool:
    if widget is None:
        return False
    try:
        if widget.property(name) == value:
            _count(owner, "state_sync_skipped", property=f"property.{name}", object_name=_object_name(widget))
            return False
        widget.setProperty(name, value)
        _count(owner, "state_sync_applied", property=f"property.{name}", object_name=_object_name(widget))
        return True
    except RuntimeError:
        return False


def set_checked_if_changed(widget: QtWidgets.QAbstractButton | None, checked: bool, *, owner: object | None = None) -> bool:
    if widget is None:
        return False
    target = bool(checked)
    try:
        if bool(widget.isChecked()) == target:
            _count(owner, "state_sync_skipped", property="checked", object_name=_object_name(widget))
            return False
        blocker = QtCore.QSignalBlocker(widget)
        try:
            widget.setChecked(target)
        finally:
            del blocker
        _count(owner, "state_sync_applied", property="checked", object_name=_object_name(widget))
        return True
    except RuntimeError:
        return False


def set_combo_current_data_if_changed(combo: QtWidgets.QComboBox | None, value: Any, *, owner: object | None = None) -> bool:
    if combo is None:
        return False
    try:
        idx = combo.findData(value)
        if idx < 0:
            _count(owner, "state_sync_skipped", property="combo_missing_data", object_name=_object_name(combo))
            return False
        if int(combo.currentIndex()) == int(idx):
            _count(owner, "state_sync_skipped", property="currentIndex", object_name=_object_name(combo))
            return False
        blocker = QtCore.QSignalBlocker(combo)
        try:
            combo.setCurrentIndex(idx)
        finally:
            del blocker
        _count(owner, "state_sync_applied", property="currentIndex", object_name=_object_name(combo))
        return True
    except RuntimeError:
        return False


def set_spin_value_if_changed(spin: QtWidgets.QAbstractSpinBox | None, value: Any, *, owner: object | None = None) -> bool:
    if spin is None or not hasattr(spin, "value") or not hasattr(spin, "setValue"):
        return False
    try:
        current = spin.value()  # type: ignore[attr-defined]
        target = float(value) if isinstance(spin, QtWidgets.QDoubleSpinBox) else int(value)
        if isinstance(spin, QtWidgets.QDoubleSpinBox):
            if abs(float(current) - float(target)) <= 1e-12:
                _count(owner, "state_sync_skipped", property="value", object_name=_object_name(spin))
                return False
        elif int(current) == int(target):
            _count(owner, "state_sync_skipped", property="value", object_name=_object_name(spin))
            return False
        blocker = QtCore.QSignalBlocker(spin)
        try:
            spin.setValue(target)  # type: ignore[attr-defined]
        finally:
            del blocker
        _count(owner, "state_sync_applied", property="value", object_name=_object_name(spin))
        return True
    except (RuntimeError, TypeError, ValueError):
        return False


def set_line_text_if_changed(edit: QtWidgets.QLineEdit | None, text: str, *, owner: object | None = None) -> bool:
    if edit is None:
        return False
    target = str(text)
    try:
        if str(edit.text()) == target:
            _count(owner, "state_sync_skipped", property="line_text", object_name=_object_name(edit))
            return False
        blocker = QtCore.QSignalBlocker(edit)
        try:
            edit.setText(target)
        finally:
            del blocker
        _count(owner, "state_sync_applied", property="line_text", object_name=_object_name(edit))
        return True
    except RuntimeError:
        return False
