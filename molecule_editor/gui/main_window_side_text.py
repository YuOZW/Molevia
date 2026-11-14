from __future__ import annotations

from typing import Any, Optional

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.coordinate_text import molecule_to_coordinate_text, normalize_coordinate_text_format
from molecule_editor.core.structure_sets import structure_set_to_xyz_text
from molecule_editor.gui.main_window_constants import STRUCTURE_SET_ROLE, SUMMARY_ROLE
from molecule_editor.core.coordinate_text_parser import update_molecule_from_coordinate_text
from molecule_editor.core.documents import document_label
from molecule_editor.core.molecule_io import (
    molecule_summary_text as _core_molecule_summary_text,
    molecule_to_xyz_text as _core_molecule_to_xyz_text,
    update_molecule_from_xyz_text,
)
from molecule_editor.core.models import Molecule
from molecule_editor.core.performance import perf_span
from molecule_editor.core.ux_responsiveness import (
    current_ux_input,
    current_ux_input_metadata,
    ux_input_backlog_depth,
    ux_input_coalesced,
    ux_input_context_from_metadata,
    ux_input_settled_if_no_pending,
    ux_input_visual_commit_done,
    ux_input_visual_commit_requested,
)
from molecule_editor.gui.main_window_constants import TREE_SUMMARY_LAZY_ROLE


def _legacy_side_text_function(name: str, fallback):  # noqa: ANN001, ANN201
    """Resolve side-text functions while preserving legacy monkeypatch points."""
    import sys

    legacy = sys.modules.get("molecule_editor.gui.main_window_view_state")
    func = getattr(legacy, name, None) if legacy is not None else None
    return func if callable(func) else fallback


def _molecule_to_xyz_text(mol):  # noqa: ANN001, ANN201
    return _legacy_side_text_function("molecule_to_xyz_text", _core_molecule_to_xyz_text)(mol)


def _molecule_to_coordinate_text(mol, fmt="xyz"):  # noqa: ANN001, ANN201
    fmt = normalize_coordinate_text_format(fmt)
    if fmt == "xyz":
        return _molecule_to_xyz_text(mol)
    return molecule_to_coordinate_text(mol, fmt)


def _molecule_summary_text(mol):  # noqa: ANN001, ANN201
    return _legacy_side_text_function("molecule_summary_text", _core_molecule_summary_text)(mol)


def _instance_side_text_function(instance, attr_name: str, fallback):  # noqa: ANN001, ANN201
    """Resolve side-text functions via instance hooks first.

    ``MainWindowViewStateMixin`` historically imported ``molecule_to_xyz_text``
    and ``molecule_summary_text`` directly.  Several tests and downstream
    extensions monkeypatch those legacy module globals.  After the 1.1.112
    side-text split, resolving only from this module can bypass those
    monkeypatches in real Qt test runs.  Prefer an instance hook when present
    so classes inheriting from ``MainWindowViewStateMixin`` can explicitly
    delegate to their original module globals, then fall back to the module
    compatibility resolver above.
    """
    func = getattr(instance, attr_name, None)
    return func if callable(func) else fallback


class MainWindowSideTextMixin:
    def _ensure_side_text_refresh_state(self) -> None:
        if hasattr(self, "_side_text_refresh_state_initialized"):
            return
        self._side_text_refresh_state_initialized = True
        self._coordinate_text_dirty = True
        self._summary_text_dirty = True
        self._calculation_text_dirty = True
        self._coordinate_text_cache_key = None
        self._coordinate_text_cache_text = ""
        self._summary_text_cache_key = None
        self._summary_text_cache_text = ""
        self._calculation_text_cache_key = None
        self._calculation_text_cache_text = ""
        self._last_coordinate_text_displayed = None
        self._last_summary_text_displayed = None
        self._last_calculation_text_displayed = None
        self._coordinate_text_format = normalize_coordinate_text_format(getattr(self, "_coordinate_text_format", "xyz"))
        self._coordinate_structure_set_control_set_id = ""
        self._side_text_refresh_flushing = False
        self._side_text_deferred_refresh_pending = False
        self._side_text_deferred_update_coordinate = False
        self._side_text_deferred_refresh_input_metadata = None
        self._side_text_deferred_refresh_delay_ms = 80
        self._side_text_deferred_refresh_timer = None
        if isinstance(self, QtCore.QObject):
            timer = QtCore.QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._flush_deferred_side_text_refresh)
            self._side_text_deferred_refresh_timer = timer


    def _side_text_latency_sensitive_input_types(self) -> set[str]:
        return {
            "tree_navigation",
            "file_open_load",
            "file_open_async_result",
            "tool_button_click",
            "tool_toggle",
            "tool_combo",
            "crystal_overlay_toggle",
            "tab_switch",
        }

    def _should_defer_side_text_refresh_for_current_input(self) -> bool:
        if bool(getattr(self, "_side_text_refresh_flushing", False)):
            return False
        context = current_ux_input()
        if context is None:
            return False
        return str(getattr(context, "input_type", "") or "") in self._side_text_latency_sensitive_input_types()

    def _schedule_deferred_side_text_refresh(self, *, update_coordinate: bool = True, reason: str = "side_panel_idle_refresh") -> None:
        self._ensure_side_text_refresh_state()
        already_pending = bool(getattr(self, "_side_text_deferred_refresh_pending", False))
        self._side_text_deferred_refresh_pending = True
        self._side_text_deferred_update_coordinate = bool(getattr(self, "_side_text_deferred_update_coordinate", False)) or bool(update_coordinate)
        if not already_pending:
            self._side_text_deferred_refresh_input_metadata = current_ux_input_metadata()
            ux_input_visual_commit_requested(surface="side_panel", reason=reason)
        else:
            ux_input_coalesced(1, queue="side_panel_refresh", reason=reason)
        ux_input_backlog_depth(1, queue="side_panel_refresh", reason=reason)
        timer = getattr(self, "_side_text_deferred_refresh_timer", None)
        if timer is None:
            self._flush_deferred_side_text_refresh()
            return
        if timer.isActive():
            timer.stop()
        timer.start(int(getattr(self, "_side_text_deferred_refresh_delay_ms", 80)))

    def _flush_deferred_side_text_refresh(self) -> None:
        self._ensure_side_text_refresh_state()
        if not bool(getattr(self, "_side_text_deferred_refresh_pending", False)):
            return
        update_coordinate = bool(getattr(self, "_side_text_deferred_update_coordinate", False))
        metadata = getattr(self, "_side_text_deferred_refresh_input_metadata", None)
        self._side_text_deferred_refresh_pending = False
        self._side_text_deferred_update_coordinate = False
        self._side_text_deferred_refresh_input_metadata = None
        with ux_input_context_from_metadata(metadata):
            self._side_text_refresh_flushing = True
            try:
                self._refresh_side_texts(update_coordinate=update_coordinate, force_immediate=True)
            finally:
                self._side_text_refresh_flushing = False
            ux_input_visual_commit_done(surface="side_panel", reason="side_panel_idle_refresh")
            ux_input_settled_if_no_pending(current_ux_input(), surface="side_panel", reason="side_panel_idle_refresh_complete")

    def _side_text_current_tab_index(self) -> int:
        tabs = getattr(self, "tabs", None)
        if tabs is None:
            return -1
        try:
            return int(tabs.currentIndex())
        except Exception:
            return -1

    def _is_coordinate_tab_visible(self) -> bool:
        return self._side_text_current_tab_index() == 1

    def _is_summary_tab_visible(self) -> bool:
        return self._side_text_current_tab_index() == 2

    def _is_calculation_tab_visible(self) -> bool:
        return self._side_text_current_tab_index() == 3

    def _side_text_molecule_cache_key(self, mol: Optional[Molecule]) -> tuple[Any, ...]:
        if mol is None:
            return (None,)
        return (
            id(mol),
            len(getattr(mol, "atoms", []) or []),
            len(getattr(mol, "bonds", []) or []),
            bool(getattr(mol, "modified", False)),
            str(getattr(mol, "path", "") or ""),
            str(getattr(mol, "source_format", "") or ""),
        )

    def _coordinate_text_format_value(self) -> str:
        combo = getattr(self, "coordinate_format_combo", None)
        if combo is not None:
            try:
                data = combo.currentData()
                if data is not None:
                    value = normalize_coordinate_text_format(str(data))
                    self._coordinate_text_format = value
                    return value
            except Exception:
                pass
        value = normalize_coordinate_text_format(getattr(self, "_coordinate_text_format", "xyz"))
        self._coordinate_text_format = value
        return value

    def on_coordinate_format_changed(self) -> None:
        self._ensure_side_text_refresh_state()
        self._coordinate_text_format = self._coordinate_text_format_value()
        self._coordinate_text_dirty = True
        self._coordinate_text_cache_key = None
        self.refresh_coordinate_text_if_visible(mark_dirty=True)

    def on_coordinate_all_structures_toggled(self, checked: bool) -> None:
        del checked
        self._ensure_side_text_refresh_state()
        self._coordinate_text_dirty = True
        self._coordinate_text_cache_key = None
        self.refresh_coordinate_text_if_visible(mark_dirty=False)

    def _coordinate_selected_structure_set(self):  # noqa: ANN201
        tree = getattr(self, "tree", None)
        item = tree.currentItem() if tree is not None else None
        if item is None or not item.data(0, STRUCTURE_SET_ROLE):
            return None
        resolver = getattr(self, "_structure_set_for_tree_item", None)
        return resolver(item) if callable(resolver) else None

    def _sync_coordinate_structure_set_control(self):  # noqa: ANN201
        control = getattr(self, "coordinate_all_structures_check", None)
        structure_set = self._coordinate_selected_structure_set()
        if control is None:
            return structure_set
        enabled = bool(structure_set is not None and len(structure_set.molecules) > 1)
        blocker = QtCore.QSignalBlocker(control)
        try:
            control.setEnabled(enabled)
            set_id = str(getattr(structure_set, "set_id", "") or "")
            if set_id != self._coordinate_structure_set_control_set_id:
                control.setChecked(False)
            self._coordinate_structure_set_control_set_id = set_id
            if not enabled:
                control.setChecked(False)
        finally:
            del blocker
        return structure_set if enabled and control.isChecked() else None

    def _set_plain_text_if_changed(self, editor: QtWidgets.QPlainTextEdit, text: str, *, cache_attr: str, event_name: str) -> None:
        previous = getattr(self, cache_attr, None)
        if previous == text:
            with perf_span(f"{event_name}.noop", text_length=len(text)):
                return
        with perf_span(event_name, text_length=len(text)):
            editor.setPlainText(text)
        setattr(self, cache_attr, text)

    def _mark_side_texts_dirty(self, *, coordinate: bool = True, summary: bool = True, calculation: bool = True) -> None:
        self._ensure_side_text_refresh_state()
        if coordinate:
            self._coordinate_text_dirty = True
            self._coordinate_text_cache_key = None
        if summary:
            self._summary_text_dirty = True
            self._summary_text_cache_key = None
        if calculation:
            self._calculation_text_dirty = True
            self._calculation_text_cache_key = None

    def _on_side_text_tab_changed(self, index: int) -> None:
        self._ensure_side_text_refresh_state()
        ensure_content = getattr(self, "_ensure_side_tab_content", None)
        if callable(ensure_content):
            ensure_content(int(index))
        with perf_span("gui.main_window.side_text_tab_changed", index=int(index)):
            if self._should_defer_side_text_refresh_for_current_input() and int(index) in {1, 2, 3}:
                self._mark_side_texts_dirty(coordinate=int(index) == 1, summary=int(index) == 2, calculation=int(index) == 3)
                self._schedule_deferred_side_text_refresh(
                    update_coordinate=int(index) == 1,
                    reason="side_text_tab_changed",
                )
                return
            if index == 1:
                self.refresh_coordinate_text(force=False)
            elif index == 2:
                self.refresh_summary_text(force=False)
            elif index == 3:
                self.refresh_calculation_text(force=False)

    def refresh_coordinate_text(self, force: bool = True) -> None:
        self._ensure_side_text_refresh_state()
        if getattr(self, "coordinate_editor", None) is None:
            if not force and not self._is_coordinate_tab_visible():
                self._coordinate_text_dirty = True
                return
            ensure_content = getattr(self, "_ensure_side_tab_content", None)
            if callable(ensure_content):
                ensure_content(1)
        if getattr(self, "coordinate_editor", None) is None:
            self._coordinate_text_dirty = True
            return
        mol = self.view.molecule
        selected_structure_set = self._sync_coordinate_structure_set_control()
        fmt = "xyz" if selected_structure_set is not None else self._coordinate_text_format_value()
        set_key = () if selected_structure_set is None else (
            selected_structure_set.set_id,
            tuple(self._side_text_molecule_cache_key(member) for member in selected_structure_set.molecules),
        )
        key = self._side_text_molecule_cache_key(mol) + (fmt,) + set_key
        visible = self._is_coordinate_tab_visible()
        atom_count = len(getattr(mol, "atoms", []) or []) if mol is not None else 0
        with perf_span(
            "gui.main_window.refresh_coordinate_text",
            atom_count=atom_count,
            force=bool(force),
            visible=bool(visible),
            dirty=bool(self._coordinate_text_dirty),
        ):
            if not visible and not force:
                self._coordinate_text_dirty = True
                with perf_span("gui.main_window.refresh_coordinate_text.deferred", atom_count=atom_count):
                    return
            self._coordinate_text_updating = True
            try:
                with perf_span("gui.main_window.refresh_coordinate_text.document_capabilities"):
                    caps = self._document_capabilities(mol)
                read_only = selected_structure_set is not None or not caps.coordinate_text_editable
                with perf_span("gui.main_window.refresh_coordinate_text.set_read_only", read_only=read_only):
                    self.coordinate_editor.setReadOnly(read_only)
                    if hasattr(self, "apply_coordinate_button"):
                        self.apply_coordinate_button.setEnabled(selected_structure_set is None and caps.coordinate_text_editable)
                if self._coordinate_text_cache_key == key and not self._coordinate_text_dirty:
                    text = self._coordinate_text_cache_text
                    with perf_span("gui.main_window.refresh_coordinate_text.cache_hit", text_length=len(text)):
                        pass
                else:
                    with perf_span("gui.main_window.refresh_coordinate_text.molecule_to_coordinate_text", format=fmt):
                        if selected_structure_set is not None:
                            text = structure_set_to_xyz_text(selected_structure_set.molecules)
                        elif fmt == "xyz":
                            text = _instance_side_text_function(
                                self,
                                "_side_text_molecule_to_xyz_text",
                                _molecule_to_xyz_text,
                            )(mol) if mol else ""
                        else:
                            text = _instance_side_text_function(
                                self,
                                "_side_text_molecule_to_coordinate_text",
                                _molecule_to_coordinate_text,
                            )(mol, fmt) if mol else ""
                    self._coordinate_text_cache_key = key
                    self._coordinate_text_cache_text = text
                self._set_plain_text_if_changed(
                    self.coordinate_editor,
                    text,
                    cache_attr="_last_coordinate_text_displayed",
                    event_name="gui.main_window.refresh_coordinate_text.coordinate_editor.setPlainText",
                )
                self._coordinate_text_dirty = False
            finally:
                self._coordinate_text_updating = False

    def refresh_coordinate_text_if_visible(self, *, mark_dirty: bool = True) -> None:
        self._ensure_side_text_refresh_state()
        if mark_dirty:
            self._coordinate_text_dirty = True
            self._coordinate_text_cache_key = None
        if self._is_coordinate_tab_visible():
            self.refresh_coordinate_text(force=False)
            return
        with perf_span("gui.main_window.refresh_coordinate_text_if_visible.deferred"):
            return

    def refresh_summary_text(self, force: bool = True) -> None:
        self._ensure_side_text_refresh_state()
        if getattr(self, "summary_text", None) is None:
            if not force and not self._is_summary_tab_visible():
                self._summary_text_dirty = True
                return
            ensure_content = getattr(self, "_ensure_side_tab_content", None)
            if callable(ensure_content):
                ensure_content(2)
        if getattr(self, "summary_text", None) is None:
            self._summary_text_dirty = True
            return
        mol = self.view.molecule
        visible = self._is_summary_tab_visible()
        current_item = self.tree.currentItem() if hasattr(self, "tree") else None
        if visible and current_item is not None and hasattr(self, "_resolve_tree_item_summary"):
            lazy = str(current_item.data(0, TREE_SUMMARY_LAZY_ROLE) or "")
            if lazy:
                with perf_span("gui.main_window.refresh_summary_text.resolve_lazy_tree_summary", lazy=lazy):
                    self._current_tree_summary = self._resolve_tree_item_summary(current_item)
            else:
                self._current_tree_summary = str(current_item.data(0, SUMMARY_ROLE) or "")
        key = (self._side_text_molecule_cache_key(mol), str(self._current_tree_summary or ""))
        with perf_span(
            "gui.main_window.refresh_summary_text",
            atom_count=len(getattr(mol, "atoms", []) or []) if mol is not None else 0,
            force=bool(force),
            visible=bool(visible),
            dirty=bool(self._summary_text_dirty),
        ):
            if not visible and not force:
                self._summary_text_dirty = True
                with perf_span("gui.main_window.refresh_summary_text.deferred"):
                    return
            if self._summary_text_cache_key == key and not self._summary_text_dirty:
                summary = self._summary_text_cache_text
                with perf_span("gui.main_window.refresh_summary_text.cache_hit", text_length=len(summary)):
                    pass
            else:
                if self._current_tree_summary:
                    summary = self._current_tree_summary + "\n"
                else:
                    with perf_span("gui.main_window.refresh_summary_text.molecule_summary_text"):
                        summary = _instance_side_text_function(
                            self,
                            "_side_text_molecule_summary_text",
                            _molecule_summary_text,
                        )(mol) if mol else ""
                self._summary_text_cache_key = key
                self._summary_text_cache_text = summary
            self._set_plain_text_if_changed(
                self.summary_text,
                summary,
                cache_attr="_last_summary_text_displayed",
                event_name="gui.main_window.refresh_summary_text.summary_text.setPlainText",
            )
            self._summary_text_dirty = False

    def refresh_summary_text_if_visible(self, *, mark_dirty: bool = True) -> None:
        self._ensure_side_text_refresh_state()
        if mark_dirty:
            self._summary_text_dirty = True
            self._summary_text_cache_key = None
        if self._is_summary_tab_visible():
            self.refresh_summary_text(force=False)
            return
        with perf_span("gui.main_window.refresh_summary_text_if_visible.deferred"):
            return

    def refresh_calculation_text(self, force: bool = True) -> None:
        self._ensure_side_text_refresh_state()
        if getattr(self, "calculation_text", None) is None:
            if not force and not self._is_calculation_tab_visible():
                self._calculation_text_dirty = True
                return
            ensure_content = getattr(self, "_ensure_side_tab_content", None)
            if callable(ensure_content):
                ensure_content(3)
        if getattr(self, "calculation_text", None) is None:
            self._calculation_text_dirty = True
            return
        mol = self.view.molecule
        current_item = self.tree.currentItem() if hasattr(self, "tree") else None
        key = (self._side_text_molecule_cache_key(mol), id(current_item), str(self._current_tree_summary or ""))
        visible = self._is_calculation_tab_visible()
        with perf_span(
            "gui.main_window.refresh_calculation_text",
            atom_count=len(getattr(mol, "atoms", []) or []) if mol is not None else 0,
            force=bool(force),
            visible=bool(visible),
            dirty=bool(self._calculation_text_dirty),
        ):
            if not visible and not force:
                self._calculation_text_dirty = True
                with perf_span("gui.main_window.refresh_calculation_text.deferred"):
                    return
            if self._calculation_text_cache_key == key and not self._calculation_text_dirty:
                calculation_summary = self._calculation_text_cache_text
                with perf_span("gui.main_window.refresh_calculation_text.cache_hit", text_length=len(calculation_summary)):
                    pass
            else:
                with perf_span("gui.main_window.refresh_calculation_text.calculation_result_text"):
                    calculation_summary = self._calculation_result_text_for_current_item()
                self._calculation_text_cache_key = key
                self._calculation_text_cache_text = calculation_summary
            self._set_plain_text_if_changed(
                self.calculation_text,
                calculation_summary,
                cache_attr="_last_calculation_text_displayed",
                event_name="gui.main_window.refresh_calculation_text.calculation_text.setPlainText",
            )
            self._calculation_text_dirty = False

    def refresh_calculation_text_if_visible(self, *, mark_dirty: bool = True) -> None:
        self._ensure_side_text_refresh_state()
        if mark_dirty:
            self._calculation_text_dirty = True
            self._calculation_text_cache_key = None
        if self._is_calculation_tab_visible():
            self.refresh_calculation_text(force=False)
            return
        with perf_span("gui.main_window.refresh_calculation_text_if_visible.deferred"):
            return

    def _on_coordinate_text_changed(self) -> None:
        if self._coordinate_text_updating:
            return
        self._coordinate_apply_timer.start(700)

    def _apply_coordinate_text_from_timer(self) -> None:
        if self.tabs.currentIndex() == 1:
            self.apply_coordinate_text(silent=True)

    def apply_coordinate_text(self, silent: bool = False) -> None:
        if getattr(self, "coordinate_editor", None) is None:
            ensure_content = getattr(self, "_ensure_side_tab_content", None)
            if callable(ensure_content):
                ensure_content(1)
        if getattr(self, "coordinate_editor", None) is None:
            return
        if self._coordinate_selected_structure_set() is not None and bool(getattr(self.coordinate_all_structures_check, "isChecked", lambda: False)()):
            return
        mol = self.view.molecule
        if mol is None:
            return
        if not self._document_capabilities(mol).coordinate_text_editable:
            if not silent:
                kind = document_label(self._document_kind(mol))
                QtWidgets.QMessageBox.information(self, "座標適用", f"{kind} は座標テキストから直接編集できません。通常分子として抽出してから編集してください。")
            return
        fmt = self._coordinate_text_format_value()
        text = self.coordinate_editor.toPlainText()
        try:
            self._push_undo_snapshot()
            parsed = update_molecule_from_coordinate_text(mol, text, preferred_format=fmt)
        except Exception as exc:
            self._undo.setdefault(id(mol), []).pop() if self._undo.get(id(mol)) else None
            if not silent:
                QtWidgets.QMessageBox.warning(self, "座標適用エラー", str(exc))
            return
        self.view.update_geometry_after_edit()
        self._mark_side_texts_dirty(coordinate=True, summary=True, calculation=True)
        self._refresh_side_texts(update_coordinate=False)
        label = getattr(parsed, "label", "座標")
        atom_count = len(getattr(mol, "atoms", []) or [])
        self.statusBar().showMessage(f"座標を反映しました: {label}, {atom_count} atoms", 3000)
