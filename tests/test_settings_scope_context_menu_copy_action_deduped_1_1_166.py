from __future__ import annotations

import pytest
from PySide6 import QtWidgets

from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.gui.workflow_context_menu import EDITABLE_COPY_ACTION_ID, EDITABLE_COPY_ACTION_TEXT
from tests.qt_test_utils import make_qt_app


def _mol(
    name: str,
    *,
    path: str = "water.xyz",
    source_format: str = "xyz",
    read_only: bool = False,
    metadata: dict | None = None,
) -> Molecule:
    return Molecule(
        name=name,
        path=path,
        atoms=[Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 0.96)],
        bonds=[Bond(0, 1, 1)],
        source_format=source_format,
        read_only=read_only,
        metadata=dict(metadata or {}),
    )


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _visible_action_texts(menu: QtWidgets.QMenu) -> list[str]:
    return [action.text() for action in menu.actions() if not action.isSeparator()]


def _copy_action_count(menu: QtWidgets.QMenu) -> int:
    count = 0
    for action in menu.actions():
        if action.isSeparator():
            continue
        if action.property("workflow_context_action_id") == EDITABLE_COPY_ACTION_ID:
            count += 1
        elif action.property("settings_scope_action_id") == EDITABLE_COPY_ACTION_ID:
            count += 1
    return count


def test_tree_context_menu_does_not_add_settings_scope_duplicate_copy_action(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        log = annotate_document_kind(
            _mol("calc", path="calc.log", source_format="gaussian_log", read_only=True),
            DocumentKind.CALCULATION,
        )
        menu = QtWidgets.QMenu(win)
        win._add_workflow_context_actions_to_menu(menu, log)
        workflow_has_copy = win._menu_has_editable_copy_action(menu)
        if menu.actions():
            menu.addSeparator()
        win._add_settings_scope_context_actions_to_menu(menu, (log,), include_editable_copy=not workflow_has_copy)

        texts = _visible_action_texts(menu)
        assert texts.count(EDITABLE_COPY_ACTION_TEXT) == 1
        assert "編集用コピーを作成" not in texts
        assert "このステップを抽出" not in texts
        assert "この構造から構造編集用コピーを作成" not in texts
        assert _copy_action_count(menu) == 1
    finally:
        win.close()


def test_settings_scope_still_provides_canonical_copy_action_when_workflow_has_none(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        editable = _mol("editable")
        menu = QtWidgets.QMenu(win)
        win._add_workflow_context_actions_to_menu(menu, editable)
        workflow_has_copy = win._menu_has_editable_copy_action(menu)
        if menu.actions():
            menu.addSeparator()
        win._add_settings_scope_context_actions_to_menu(menu, (editable,), include_editable_copy=not workflow_has_copy)

        texts = _visible_action_texts(menu)
        assert texts.count(EDITABLE_COPY_ACTION_TEXT) == 1
        assert _copy_action_count(menu) == 1
    finally:
        win.close()
