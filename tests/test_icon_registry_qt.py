from __future__ import annotations

import os

import pytest


def test_qaction_icon_application_sets_tooltip_and_property() -> None:
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtGui, QtWidgets
    from molecule_editor.gui.icon_registry import apply_icon_to_action, load_icon

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    action = QtGui.QAction("ファイルを開く...")
    assert not load_icon("file_open", app=app).isNull()
    assert apply_icon_to_action(action, "file_open") is True
    assert not action.icon().isNull()
    assert action.toolTip()
    assert action.statusTip()
    assert action.property("molevia_icon_id") == "file_open"


def test_missing_icon_is_safe() -> None:
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from molecule_editor.gui.icon_registry import load_icon

    icon = load_icon("does_not_exist")
    assert icon.isNull()
