from __future__ import annotations
from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.gui.file_drop import event_local_file_paths
from molecule_editor.gui.windows_file_drop import enable_windows_shell_file_drop, paths_from_native_drop_message

class MainWindowInputEventsMixin:
    def _is_undo_key_event(self, event: QtCore.QEvent) -> bool:
        if event.type() != QtCore.QEvent.Type.KeyPress:
            return False
        key_event = event
        if key_event.matches(QtGui.QKeySequence.StandardKey.Undo):
            return True
        return False
    def _is_redo_key_event(self, event: QtCore.QEvent) -> bool:
        if event.type() != QtCore.QEvent.Type.KeyPress:
            return False
        key_event = event
        if key_event.matches(QtGui.QKeySequence.StandardKey.Redo):
            return True
        modifiers = key_event.modifiers()
        has_ctrl = bool(modifiers & QtCore.Qt.KeyboardModifier.ControlModifier)
        has_shift = bool(modifiers & QtCore.Qt.KeyboardModifier.ShiftModifier)
        if has_ctrl and key_event.key() == QtCore.Qt.Key.Key_Y:
            return True
        if has_ctrl and has_shift and key_event.key() == QtCore.Qt.Key.Key_Z:
            return True
        return False
    def _main_window_has_keyboard_focus(self) -> bool:
        app = QtWidgets.QApplication.instance()
        active = app.activeWindow() if app is not None else None
        return active is self

    def _handle_undo_redo_key_event(self, event: QtCore.QEvent) -> bool:
        if not self._main_window_has_keyboard_focus():
            return False
        if self._is_redo_key_event(event):
            if self.redo_action.isEnabled():
                self.redo()
            event.accept()
            return True
        if self._is_undo_key_event(event):
            if self.undo_action.isEnabled():
                self.undo()
            event.accept()
            return True
        return False
    def _drop_event_targets(self) -> tuple[QtCore.QObject, ...]:
        return tuple(getattr(self, "_drop_event_widgets", ()) or ())

    def _safe_is_ancestor_of(self, ancestor: QtWidgets.QWidget, watched: QtWidgets.QWidget) -> bool:
        try:
            return bool(ancestor.isAncestorOf(watched))
        except RuntimeError:
            return False
    def _safe_qobject_parent(self, obj: QtCore.QObject) -> QtCore.QObject | None:
        try:
            return obj.parent()
        except RuntimeError:
            return None
    def _is_descendant_of_main_window(self, watched: QtCore.QObject) -> bool:
        if watched is self:
            return True
        if isinstance(watched, QtWidgets.QWidget):
            return self._safe_is_ancestor_of(self, watched)
        if isinstance(watched, QtGui.QWindow):
            return self._is_related_drop_window(watched)
        parent = self._safe_qobject_parent(watched)
        while parent is not None:
            if parent is self:
                return True
            if isinstance(parent, QtWidgets.QWidget) and self._safe_is_ancestor_of(self, parent):
                return True
            if isinstance(parent, QtGui.QWindow) and self._is_related_drop_window(parent):
                return True
            parent = self._safe_qobject_parent(parent)
        return False
    def _drop_event_windows(self) -> tuple[QtGui.QWindow, ...]:
        windows: list[QtGui.QWindow] = []
        for widget in self._iter_file_drop_widgets():
            try:
                handle = widget.windowHandle()
            except RuntimeError:
                continue
            if isinstance(handle, QtGui.QWindow) and handle not in windows:
                windows.append(handle)
        return tuple(windows)
    def _is_related_drop_window(self, watched: QtGui.QWindow) -> bool:
        windows = self._drop_event_windows()
        if watched in windows:
            return True
        parent = self._safe_qobject_parent(watched)
        while parent is not None:
            if parent in windows:
                return True
            parent = self._safe_qobject_parent(parent)
        return False
    def _is_drop_event_target(self, watched: QtCore.QObject) -> bool:
        try:
            targets = self._drop_event_targets()
            if watched in targets:
                return True
            if isinstance(watched, QtGui.QWindow):
                return self._is_related_drop_window(watched)
            if isinstance(watched, QtWidgets.QWidget):
                for target in targets:
                    if isinstance(target, QtWidgets.QWidget) and self._safe_is_ancestor_of(target, watched):
                        return True
            return self._is_descendant_of_main_window(watched)
        except RuntimeError:
            return False
    def _iter_file_drop_widgets(self) -> list[QtWidgets.QWidget]:
        widgets: list[QtWidgets.QWidget] = []
        seen: set[int] = set()

        def add(widget: object) -> None:
            if not isinstance(widget, QtWidgets.QWidget):
                return
            key = id(widget)
            if key in seen:
                return
            seen.add(key)
            widgets.append(widget)
            if isinstance(widget, QtWidgets.QAbstractScrollArea):
                viewport = widget.viewport()
                if isinstance(viewport, QtWidgets.QWidget):
                    add(viewport)

        add(self)
        central = self.centralWidget() if hasattr(self, "centralWidget") else None
        add(central)
        for widget in self.findChildren(QtWidgets.QWidget):
            add(widget)
        return widgets
    def _enable_file_drop_on_window(self, window: object) -> None:
        if not isinstance(window, QtGui.QWindow):
            return
        try:
            window.setAcceptDrops(True)
            window.installEventFilter(self)
            enable_windows_shell_file_drop(window)
        except (AttributeError, RuntimeError, TypeError):
            return
    def _enable_file_drop_on_widget(self, widget: object) -> None:
        if not isinstance(widget, QtWidgets.QWidget):
            self._enable_file_drop_on_window(widget)
            return
        try:
            widget.setAcceptDrops(True)
            widget.installEventFilter(self)
            enable_windows_shell_file_drop(widget)
            self._enable_file_drop_on_window(widget.windowHandle())
        except RuntimeError:
            return
    def _install_file_drop_support(self) -> None:
        self._drop_event_widgets = set(getattr(self, "_drop_event_widgets", set()) or set())
        for widget in self._iter_file_drop_widgets():
            self._enable_file_drop_on_widget(widget)

        app = QtWidgets.QApplication.instance()
        if app is not None and not bool(getattr(self, "_global_event_filter_installed", False)):
            app.installEventFilter(self)
            self._global_event_filter_installed = True
    def _local_file_drop_paths(self, event: QtCore.QEvent) -> list[str]:
        if not isinstance(event, (QtGui.QDragEnterEvent, QtGui.QDragMoveEvent, QtGui.QDropEvent)):
            return []
        return event_local_file_paths(event)
    def _handle_file_drag_or_drop_event(self, event: QtCore.QEvent) -> bool:
        if hasattr(self, "_visualization_tool_active") and self._visualization_tool_active():
            event.ignore()
            return True
        paths = self._local_file_drop_paths(event)
        if not paths:
            return False
        if event.type() in {QtCore.QEvent.Type.DragEnter, QtCore.QEvent.Type.DragMove}:
            event.acceptProposedAction()
            return True
        if event.type() == QtCore.QEvent.Type.Drop:
            self.open_paths(paths)
            event.acceptProposedAction()
            return True
        return False
    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        event_type = event.type()
        tree_navigation_handler = getattr(self, "_handle_tree_selection_navigation_event", None)
        if callable(tree_navigation_handler):
            tree_navigation_handler(watched, event)
        if event_type == QtCore.QEvent.Type.KeyPress and self._handle_undo_redo_key_event(event):
            return True
        if isinstance(watched, (QtWidgets.QMenuBar, QtWidgets.QMenu)) and event_type in {
            QtCore.QEvent.Type.MouseButtonPress,
            QtCore.QEvent.Type.MouseButtonRelease,
            QtCore.QEvent.Type.Hide,
            QtCore.QEvent.Type.Show,
        }:
            self._reset_view_interaction_after_menu()
        if event_type == QtCore.QEvent.Type.Wheel and bool(watched.property("molevia_ignore_wheel")):
            event.ignore()
            return True
        if event_type in {
            QtCore.QEvent.Type.DragEnter,
            QtCore.QEvent.Type.DragMove,
            QtCore.QEvent.Type.Drop,
        } and self._is_drop_event_target(watched):
            if self._handle_file_drag_or_drop_event(event):
                return True
        return super().eventFilter(watched, event)
    def nativeEvent(self, event_type: bytes | bytearray | str, message: object):
        paths = paths_from_native_drop_message(message)
        if paths:
            self.open_paths(paths)
            return True, 0
        return super().nativeEvent(event_type, message)
    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        if hasattr(self, "_handle_builder_mode_escape") and self._handle_builder_mode_escape(event):
            return
        if self._handle_undo_redo_key_event(event):
            return
        super().keyPressEvent(event)
    def _install_plain_text_context_menu(self, edit: QtWidgets.QPlainTextEdit, read_only: bool) -> None:
        edit.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        edit.customContextMenuRequested.connect(
            lambda pos, e=edit, ro=read_only: self._show_plain_text_context_menu(e, pos, ro)
        )
    def _show_plain_text_context_menu(self, edit: QtWidgets.QPlainTextEdit, pos: QtCore.QPoint, read_only: bool) -> None:
        cursor = edit.textCursor()
        has_selection = cursor.hasSelection()
        menu = QtWidgets.QMenu(self)
        menu.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose, True)

        if not read_only:
            cut_action = menu.addAction("Cut")
            cut_action.setEnabled(has_selection)
            cut_action.triggered.connect(edit.cut)

        copy_action = menu.addAction("Copy")
        copy_action.setEnabled(has_selection)
        copy_action.triggered.connect(edit.copy)

        if not read_only:
            paste_action = menu.addAction("Paste")
            paste_action.setEnabled(bool(QtWidgets.QApplication.clipboard().text()))
            paste_action.triggered.connect(edit.paste)

            delete_action = menu.addAction("Delete")
            delete_action.setEnabled(has_selection)

            def delete_selection() -> None:
                cur = edit.textCursor()
                if cur.hasSelection():
                    cur.removeSelectedText()
                    edit.setTextCursor(cur)

            delete_action.triggered.connect(delete_selection)
        menu.addSeparator()
        select_all_action = menu.addAction("すべて選択")
        select_all_action.setEnabled(bool(edit.toPlainText()))
        select_all_action.triggered.connect(edit.selectAll)

        menu.exec(edit.viewport().mapToGlobal(pos))
    def dragEnterEvent(self, event: QtGui.QDragEnterEvent) -> None:
        if self._handle_file_drag_or_drop_event(event):
            return
        super().dragEnterEvent(event)
    def dragMoveEvent(self, event: QtGui.QDragMoveEvent) -> None:
        if self._handle_file_drag_or_drop_event(event):
            return
        super().dragMoveEvent(event)
    def dropEvent(self, event: QtGui.QDropEvent) -> None:
        if self._handle_file_drag_or_drop_event(event):
            return
        super().dropEvent(event)
    def changeEvent(self, event: QtCore.QEvent) -> None:
        super().changeEvent(event)
        if event.type() in {
            QtCore.QEvent.Type.PaletteChange,
            QtCore.QEvent.Type.ApplicationPaletteChange,
        }:
            try:
                from molecule_editor.gui.icon_registry import refresh_main_window_icons

                refresh_main_window_icons(self)
            except Exception:
                pass
    def showEvent(self, event: QtGui.QShowEvent) -> None:
        super().showEvent(event)
        schedule = getattr(self, "_schedule_first_show_deferred_ui", None)
        if callable(schedule):
            schedule()
        view = getattr(self, "view", None)
        # LazyMoleculeViewHost must remain lightweight during an empty launch.
        # A concrete VTK view initializes itself when ensure_view() materializes
        # it after the window is visible.  Direct VTKMoleculeView instances keep
        # the historical show-time initialize behavior.
        if bool(getattr(view, "is_initialized", True)):
            initialize = getattr(view, "initialize", None)
            if callable(initialize):
                initialize()
        QtCore.QTimer.singleShot(0, self._install_file_drop_support)

