from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, Iterable, Optional, Sequence

from PySide6 import QtGui, QtWidgets

from molecule_editor.gui.icon_registry import apply_icon_to_action


ActionCallback = Callable[[QtWidgets.QMainWindow], None]
EnabledPredicate = Callable[[QtWidgets.QMainWindow], bool]


@dataclass(frozen=True)
class MainWindowActionSpec:
    """Declarative action entry for optional MainWindow extensions."""

    action_id: str
    text: str
    menu_path: Sequence[str]
    callback: ActionCallback | None = None
    shortcut: str = ""
    tooltip: str = ""
    checkable: bool = False
    separator_before: bool = False
    separator_after: bool = False
    enabled_when: Optional[EnabledPredicate] = None
    icon_id: str = ""
    handler_name: str = ""


class MainWindowActionRegistry:
    """Registry used by plugins/controllers to add menu actions safely.

    The registry is deliberately small: it only wires actions into menu paths.
    Business logic should stay in feature modules and register an action spec
    during application startup.  This prevents new features from requiring more
    direct edits to ``gui/main_window.py``.
    """

    def __init__(self) -> None:
        self._specs: Dict[str, MainWindowActionSpec] = {}

    def clear(self) -> None:
        self._specs.clear()

    def register(self, spec: MainWindowActionSpec) -> None:
        if not spec.action_id:
            raise ValueError("action_id is required")
        if not spec.menu_path:
            raise ValueError("menu_path must contain at least one menu title")
        if spec.action_id in self._specs:
            raise ValueError(f"duplicate action id: {spec.action_id}")
        self._specs[spec.action_id] = spec

    def specs(self) -> list[MainWindowActionSpec]:
        return list(self._specs.values())

    def install(self, window: QtWidgets.QMainWindow) -> Dict[str, QtGui.QAction]:
        installed: Dict[str, QtGui.QAction] = {}
        for spec in self._specs.values():
            menu = self._ensure_menu_path(window.menuBar(), spec.menu_path)
            if spec.separator_before:
                menu.addSeparator()
            action = QtGui.QAction(spec.text, window)
            action.setCheckable(spec.checkable)
            if spec.shortcut:
                action.setShortcut(QtGui.QKeySequence(spec.shortcut))
            if spec.tooltip:
                action.setToolTip(spec.tooltip)
                action.setStatusTip(spec.tooltip)
            if spec.icon_id:
                apply_icon_to_action(action, spec.icon_id)
            if spec.enabled_when is not None:
                try:
                    action.setEnabled(bool(spec.enabled_when(window)))
                except Exception:
                    action.setEnabled(False)
            callback = spec.callback
            if callback is None and spec.handler_name:
                def callback(w: QtWidgets.QMainWindow, name: str = spec.handler_name) -> None:
                    getattr(w, name)()
            if callback is None:
                action.setEnabled(False)
            else:
                action.triggered.connect(lambda _checked=False, cb=callback, w=window: cb(w))
            menu.addAction(action)
            if spec.separator_after:
                menu.addSeparator()
            installed[spec.action_id] = action
        existing = getattr(window, "_registered_extension_actions", {})
        existing.update(installed)
        setattr(window, "_registered_extension_actions", existing)
        return installed

    @staticmethod
    def _ensure_menu_path(menu_bar: QtWidgets.QMenuBar, menu_path: Sequence[str]) -> QtWidgets.QMenu:
        parent_menu: Optional[QtWidgets.QMenu] = None
        current_menu: Optional[QtWidgets.QMenu] = None
        retained = getattr(menu_bar, "_molevia_extension_menus", None)
        if retained is None:
            retained = []
            setattr(menu_bar, "_molevia_extension_menus", retained)
        for title in menu_path:
            title_text = str(title)
            actions = menu_bar.actions() if parent_menu is None else parent_menu.actions()
            current_menu = None
            for action in actions:
                menu = action.menu()
                if menu is not None and menu.title() == title_text:
                    current_menu = menu
                    break
            if current_menu is None:
                if parent_menu is None:
                    current_menu = QtWidgets.QMenu(title_text, menu_bar)
                    menu_bar.addMenu(current_menu)
                else:
                    current_menu = QtWidgets.QMenu(title_text, parent_menu)
                    parent_menu.addMenu(current_menu)
                retained.append(current_menu)
            parent_menu = current_menu
        assert current_menu is not None
        return current_menu


_GLOBAL_MAIN_WINDOW_ACTIONS = MainWindowActionRegistry()


def register_main_window_action(spec: MainWindowActionSpec) -> None:
    _GLOBAL_MAIN_WINDOW_ACTIONS.register(spec)


def install_registered_main_window_actions(window: QtWidgets.QMainWindow) -> Dict[str, QtGui.QAction]:
    return _GLOBAL_MAIN_WINDOW_ACTIONS.install(window)


def registered_main_window_actions() -> Iterable[MainWindowActionSpec]:
    return _GLOBAL_MAIN_WINDOW_ACTIONS.specs()
