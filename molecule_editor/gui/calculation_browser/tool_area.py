from __future__ import annotations

import math
from typing import TYPE_CHECKING, List, Optional

from PySide6 import QtCore, QtWidgets

if TYPE_CHECKING:
    from molecule_editor.core.models import Molecule
from molecule_editor.core.startup_trace import startup_duration, startup_timer, startup_trace_enabled

from molecule_editor.config.constants import (
    ATOM_LABEL_MODE_LABELS,
    BOND_ORDER_DISPLAY_MODE_LABELS,
    BOND_ORDER_DISPLAY_MODES,
    COLOR_MODE_LABELS,
    COLOR_MODES,
    DISPLAY_MODE_LABELS,
    DISPLAY_MODES,
    STYLE_MODE_LABELS,
    STYLE_MODES,
    CRYSTAL_VIEW_LABELS,
)
from molecule_editor.core.documents import DocumentKind, document_kind_for_molecule, document_label
from molecule_editor.workflow import WorkflowState, workflow_state_for_molecule
from molecule_editor.core.molecule_io import molecule_summary_text
from molecule_editor.gui.numeric_controls import NumericSpinSlider, disable_wheel
from molecule_editor.gui.main_window_constants import FREQUENCY_ROLE, SUMMARY_ROLE, TD_STATE_ROLE, TREE_KIND_ROLE
from molecule_editor.gui.calculation_browser.tool_sections import ToolSection
from molecule_editor.gui.icon_registry import apply_icon_to_button
from molecule_editor.gui.calculation_browser.tool_view_profile import (
    begin_tool_view_update,
    count_tool_view,
    end_tool_view_update,
    tool_view_event,
    tool_view_span,
    tool_view_trace_enabled,
)
from molecule_editor.gui.calculation_browser.tool_area_signatures import (
    tool_area_build_signature,
    tool_area_sync_signature,
)
from molecule_editor.gui.calculation_browser.tool_area_persistence import (
    capture_control_refs,
    restore_control_refs,
    tool_area_page_key,
)
from molecule_editor.gui.calculation_browser.tool_area_state import (
    set_checked_if_changed,
    set_combo_current_data_if_changed,
    set_enabled_if_changed,
    set_line_text_if_changed,
    set_property_if_changed,
    set_spin_value_if_changed,
    set_text_if_changed,
)
from molecule_editor.gui.calculation_browser.tool_area_candidates import (
    cached_combo_options,
    calculation_availability,
    populate_combo_from_options,
    reset_tool_view_availability_cache,
)
from functools import partial
from molecule_editor.gui.calculation_browser.tool_area_signals import (
    connect_tool_signal_once,
    invoke_stored_tool_button_callback,
    set_tool_callback,
)
from molecule_editor.gui.calculation_browser.tool_area_deferred_details import (
    begin_deferred_detail_batch,
    deferred_tool_label,
    end_deferred_detail_batch,
    schedule_deferred_widget_detail,
)
from molecule_editor.gui.calculation_browser.tool_area_update_coalescing import (
    cancel_requested_tool_area_update,
    flush_requested_tool_area_update,
    request_tool_area_update,
)
from molecule_editor.gui.calculation_browser.tool_area_expansion import (
    tool_section_expansion_scope,
    tool_section_state_key,
)
from molecule_editor.gui.calculation_browser.tool_area_controllers import (
    ToolAreaBuildContext,
    dispatch_tool_area_sections,
)
from molecule_editor.settings import SettingScope, SettingsWriteTarget


def _startup_trace_tool_area_update(callback):  # noqa: ANN001, ANN201
    """Wrap tool-area updates only when startup tracing is enabled."""

    if not startup_trace_enabled():
        return callback

    def wrapped(self, item=None):  # noqa: ANN001, ANN202
        started = startup_timer()
        try:
            return callback(self, item)
        finally:
            startup_duration(
                "tool_area.update_after_open",
                started,
                item_present=item is not None,
                tree_kind=str(item.data(0, TREE_KIND_ROLE) or "") if item is not None else "",
            )

    wrapped.__name__ = callback.__name__
    wrapped.__doc__ = callback.__doc__
    return wrapped


class CalculationBrowserToolAreaMixin:
    _TOOL_AREA_CONTROL_ATTRS = (
        "_tool_animation_button",
        "_tool_animation_mode_combo",
        "_tool_animation_reverse_box",
        "_tool_animation_speed_spin",
        "_tool_visual_override_box",
        "_tool_visual_status_label",
        "_tool_visual_display_combo",
        "_tool_visual_color_combo",
        "_tool_visual_style_combo",
        "_tool_visual_bond_combo",
        "_tool_visual_label_combo",
        "_tool_visual_outline_box",
        "_tool_visual_reset_button",
        "_tool_crystal_override_box",
        "_tool_crystal_status_label",
        "_tool_crystal_display_combo",
        "_tool_crystal_a_spin",
        "_tool_crystal_b_spin",
        "_tool_crystal_c_spin",
        "_tool_crystal_reset_button",
        "_tool_crystal_overlay_override_box",
        "_tool_crystal_overlay_status_label",
        "_tool_crystal_overlay_reset_button",
        "_tool_crystal_overlay_boxes",
        "_tool_analysis_override_box",
        "_tool_analysis_status_label",
        "_tool_analysis_reset_button",
        "_tool_analysis_widgets",
    )

    def _reset_tool_area_control_refs(self) -> None:
            for name in self._TOOL_AREA_CONTROL_ATTRS:
                setattr(self, name, {} if name in {"_tool_crystal_overlay_boxes", "_tool_analysis_widgets"} else None)
            self._tool_workflow_container = None
            self._tool_workflow_layout = None
            self._tool_workflow_state = None

    def _ensure_tool_area_reuse_cache(self) -> tuple[dict[str, QtWidgets.QWidget], QtWidgets.QWidget]:
            pages = getattr(self, "_tool_area_pages", None)
            if not isinstance(pages, dict):
                pages = {}
                setattr(self, "_tool_area_pages", pages)
            host = getattr(self, "_tool_area_cache_host", None)
            if host is None:
                parent = self if isinstance(self, QtWidgets.QWidget) else getattr(self, "tool_area_widget", None)
                host = QtWidgets.QWidget(parent)
                host.setObjectName("tool_area_reuse_cache")
                host.hide()
                setattr(self, "_tool_area_cache_host", host)
            return pages, host

    def _move_widget_to_tool_area_cache(self, widget: QtWidgets.QWidget) -> None:
            if widget is None:
                return
            try:
                widget.hide()
            except RuntimeError:
                return
            if not hasattr(self, "tool_area_widget"):
                return
            _pages, host = self._ensure_tool_area_reuse_cache()
            try:
                if widget.parent() is not host:
                    widget.setParent(host)
            except RuntimeError:
                return

    def _clear_layout_to_tool_area_cache(self, layout: QtWidgets.QLayout) -> None:
            while layout.count():
                item = layout.takeAt(0)
                child_layout = item.layout()
                if child_layout is not None:
                    self._clear_layout_to_tool_area_cache(child_layout)
                    continue
                widget = item.widget()
                if widget is not None:
                    self._move_widget_to_tool_area_cache(widget)

    def _clear_tool_area(self) -> None:
            self._reset_tool_area_control_refs()
            self._tool_area_active_signature = None
            self._tool_area_active_build_signature = None
            self._tool_area_active_sync_signature = None
            while self.tool_area_layout.count():
                item = self.tool_area_layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    self._move_widget_to_tool_area_cache(widget)

    def _activate_tool_area_page(
            self,
            state: WorkflowState,
            build_signature: object | None = None,
            *,
            clear_contents: bool | None = None,
        ) -> QtWidgets.QWidget:
            pages, host = self._ensure_tool_area_reuse_cache()
            key = tool_area_page_key(state.value, build_signature)
            page = pages.get(key)
            if page is None:
                page = QtWidgets.QWidget(host)
                page.setProperty("tool_area_page", True)
                page.setProperty("tool_area_page_key", key)
                page_layout = QtWidgets.QVBoxLayout(page)
                page_layout.setContentsMargins(0, 0, 0, 0)
                page_layout.setSpacing(6)
                pages[key] = page

            while self.tool_area_layout.count():
                item = self.tool_area_layout.takeAt(0)
                widget = item.widget()
                if widget is not None and widget is not page:
                    self._move_widget_to_tool_area_cache(widget)

            layout = page.layout()
            if layout is None:
                layout = QtWidgets.QVBoxLayout(page)
                layout.setContentsMargins(0, 0, 0, 0)
                layout.setSpacing(6)
            elif clear_contents is True or (clear_contents is None and build_signature is None):
                self._clear_layout_to_tool_area_cache(layout)

            page.setObjectName("workflow_tools_container")
            page.setProperty("workflow_state", state.value)
            page.setProperty("tool_area_page_key", key)
            page.setProperty("tool_area_persistent_page", build_signature is not None)
            if page.parent() is not self.tool_area_widget:
                page.setParent(self.tool_area_widget)
            page.show()
            self.tool_area_layout.addWidget(page)
            self._tool_workflow_container = page
            self._tool_workflow_layout = layout
            self._tool_workflow_state = state
            self._tool_area_active_page = page
            return page

    def _tool_area_page_built(self, page: QtWidgets.QWidget) -> bool:
            try:
                return bool(page.property("tool_area_page_built"))
            except Exception:
                return False

    def _restore_tool_area_page_controls(self, page: QtWidgets.QWidget) -> None:
            refs = getattr(page, "_molevia_tool_area_control_refs", None)
            if isinstance(refs, dict):
                restore_control_refs(self, refs)

    def _mark_tool_area_page_built(self) -> None:
            page = getattr(self, "_tool_area_active_page", None)
            if page is None:
                return
            refs = capture_control_refs(self, self._TOOL_AREA_CONTROL_ATTRS)
            try:
                setattr(page, "_molevia_tool_area_control_refs", refs)
                page.setProperty("tool_area_page_built", True)
            except RuntimeError:
                return

    def _try_restore_persistent_tool_area_page(
            self,
            state: WorkflowState,
            build_signature: object,
            *,
            tree_kind: str,
        ) -> bool:
            with self._tool_view_span("gui.tool_view.persistent_page.lookup", workflow_state=state.value, tree_kind=tree_kind):
                page = self._activate_tool_area_page(state, build_signature, clear_contents=False)
                hit = self._tool_area_page_built(page)
                if self._tool_view_trace_enabled():
                    tool_view_event(
                        "gui.tool_view.persistent_page.hit" if hit else "gui.tool_view.persistent_page.miss",
                        workflow_state=state.value,
                        tree_kind=tree_kind,
                        page_key=str(page.property("tool_area_page_key") or ""),
                    )
                if not hit:
                    return False
                self._restore_tool_area_page_controls(page)
                return True

    def _prepare_tool_area_page(self, state: WorkflowState, build_signature: object | None = None) -> None:
            with self._tool_view_span("gui.tool_view.build.prepare_page", workflow_state=state.value):
                self._reset_tool_area_control_refs()
                with self._tool_view_span("gui.tool_view.build.page_activate", workflow_state=state.value):
                    self._activate_tool_area_page(state, build_signature, clear_contents=build_signature is None)
                self._tool_target_layout().addWidget(self._tool_label("ツール", bold=True))
                self._create_workflow_tool_region(state)

    def _tool_area_build_signature(
            self,
            item: Optional[QtWidgets.QTreeWidgetItem],
            mol: Optional[Molecule],
            state: WorkflowState,
            kind: str,
        ) -> tuple[object, ...]:
            return tool_area_build_signature(item, mol, state, kind)

    def _tool_area_sync_signature(
            self,
            item: Optional[QtWidgets.QTreeWidgetItem],
            mol: Optional[Molecule],
            state: WorkflowState,
            kind: str,
        ) -> tuple[object, ...]:
            return tool_area_sync_signature(item, mol, state, kind)

    def _tool_area_signature(
            self,
            item: Optional[QtWidgets.QTreeWidgetItem],
            mol: Optional[Molecule],
            state: WorkflowState,
            kind: str,
        ) -> tuple[object, ...]:
            # Backward-compatible wrapper for older tests/extensions.
            return self._tool_area_build_signature(item, mol, state, kind)

    def _tool_view_trace_enabled(self) -> bool:
            return tool_view_trace_enabled()

    def _tool_view_span(self, name: str, **metadata):  # noqa: ANN001
            return tool_view_span(name, **metadata)

    def _tool_view_count(self, metric: str, amount: int = 1, **metadata) -> None:  # noqa: ANN001
            count_tool_view(self, metric, amount, **metadata)

    def _tool_view_event(self, name: str, **metadata) -> None:  # noqa: ANN001
            tool_view_event(name, **metadata)

    def _begin_tool_view_deferred_details(self, *, workflow_state: str = "", tree_kind: str = "") -> int:
            return begin_deferred_detail_batch(self, workflow_state=workflow_state, tree_kind=tree_kind)

    def _end_tool_view_deferred_details(self, *, generation: int | None = None, workflow_state: str = "", tree_kind: str = "") -> None:
            end_deferred_detail_batch(self, generation=generation, workflow_state=workflow_state, tree_kind=tree_kind)

    def _defer_tool_widget_detail(
            self,
            widget: QtWidgets.QWidget | None,
            *,
            target: str,
            value,  # noqa: ANN001
            placeholder: str | None = None,
            detail_key: str = "",
        ) -> None:
            schedule_deferred_widget_detail(
                self,
                widget,
                target=target,
                value=value,
                placeholder=placeholder,
                detail_key=detail_key,
            )

    def _tool_deferred_label(self, text: str, *, placeholder: str = "…", bold: bool = False, detail_key: str = "label") -> QtWidgets.QLabel:
            self._tool_view_count("widget_created", widget_type="QLabel", text=str(text)[:80], deferred_detail=True)
            return deferred_tool_label(self, text, placeholder=placeholder, bold=bold, detail_key=detail_key)

    def _connect_tool_signal_once(
            self,
            widget: QtWidgets.QWidget,
            signal_name: str,
            signal,  # noqa: ANN001
            slot,  # noqa: ANN001
            *,
            key: str | None = None,
            widget_type: str | None = None,
            **metadata,  # noqa: ANN001
        ) -> bool:
            return connect_tool_signal_once(
                self,
                widget,
                signal_name,
                signal,
                slot,
                key=key,
                widget_type=widget_type,
                **metadata,
            )

    def _on_workflow_tool_button_clicked(self, _checked: bool = False) -> None:
            button = self.sender()
            callback = getattr(button, "_molevia_tool_callback", None)
            if callback is None:
                return
            action_name = str(getattr(button, "_molevia_tool_action_name", "") or getattr(button, "text", lambda: "")() or "tool_button")
            modal = bool(getattr(button, "_molevia_tool_modal_launch_candidate", False))
            self._invoke_workflow_tool_button_callback(callback, action_name=action_name, modal_launch_candidate=modal)

    def _tool_section_state_storage(self) -> dict[str, bool]:
            states = getattr(self, "_tool_section_states", None)
            if not isinstance(states, dict):
                states = {}
                setattr(self, "_tool_section_states", states)
            return states

    def _tool_section_expansion_scope(
            self,
            item: Optional[QtWidgets.QTreeWidgetItem],
            mol: Optional[Molecule],
            state: WorkflowState,
            kind: str,
        ) -> tuple[object, ...]:
            return tool_section_expansion_scope(item, mol, state, kind)

    def _current_tool_section_state_key(self, section_key: str) -> str:
            scope = getattr(self, "_tool_section_expansion_scope_value", None)
            return tool_section_state_key(scope, str(section_key))

    def _resolve_tool_section_expanded(self, section_key: str, _requested_default: bool = True) -> bool:
            states = self._tool_section_state_storage()
            scoped_key = self._current_tool_section_state_key(section_key)
            if scoped_key in states:
                return bool(states[scoped_key])
            # Legacy compatibility for any tests/extensions that populated the
            # old global section-key map before 1.1.162.  New sections still
            # default to collapsed when no explicit user state exists.
            if str(section_key) in states:
                return bool(states[str(section_key)])
            return False

    def _on_tool_section_toggled(self, key: str, is_expanded: bool) -> None:
            states = self._tool_section_state_storage()
            state_key = ""
            sender = self.sender() if hasattr(self, "sender") else None
            if sender is not None:
                try:
                    state_key = str(sender.property("molevia_tool_section_state_key") or "")
                except RuntimeError:
                    state_key = ""
            if not state_key:
                state_key = self._current_tool_section_state_key(str(key))
            states[state_key] = bool(is_expanded)
            self._tool_view_count("section_expansion_changed", section_key=str(key), expanded=bool(is_expanded))

    def _on_tool_combo_current_index_changed(self, _index: int) -> None:
            combo = self.sender()
            callback = getattr(combo, "_molevia_tool_callback", None)
            if callback is None:
                return
            callback(combo.currentData())

    def _on_gaussian_animation_button_clicked(self, _checked: bool = False) -> None:
            button = self.sender()
            label = str(getattr(button, "_molevia_tool_animation_label", "Animation") or "Animation")
            self._toggle_gaussian_animation(label)

    def _on_gaussian_animation_settings_changed(self, *_args) -> None:  # noqa: ANN002
            self._set_gaussian_animation_settings_from_tool()

    def _on_crystal_tool_counts_changed(self, *_args) -> None:  # noqa: ANN002
            self._apply_crystal_tool_counts()

    def _on_visual_outline_toggled(self, checked: bool) -> None:
            self._apply_visual_tool_setting("visual.outline_emphasis_enabled", bool(checked))

    def _on_crystal_overlay_scoped_box_toggled(self, checked: bool) -> None:
            box = self.sender()
            key = str(getattr(box, "_molevia_tool_setting_key", "") or box.property("molevia_setting_key") or "")
            if key:
                self._set_crystal_overlay_scoped_setting(key, bool(checked))

    def _on_analysis_spin_value_changed(self, new_value) -> None:  # noqa: ANN001
            widget = self.sender()
            key = str(getattr(widget, "_molevia_tool_setting_key", "") or widget.property("molevia_setting_key") or "")
            value_type = str(getattr(widget, "_molevia_tool_value_type", "float") or "float")
            if not key:
                return
            value = int(new_value) if value_type == "int" else float(new_value)
            self._set_analysis_tool_value(key, value)

    def _on_analysis_line_edit_finished(self) -> None:
            edit = self.sender()
            key = str(getattr(edit, "_molevia_tool_setting_key", "") or edit.property("molevia_setting_key") or "")
            if key:
                self._set_analysis_tool_value(key, edit.text())

    def _on_analysis_checkbox_toggled(self, checked: bool) -> None:
            box = self.sender()
            key = str(getattr(box, "_molevia_tool_setting_key", "") or box.property("molevia_setting_key") or "")
            if key:
                self._set_analysis_tool_value(key, bool(checked))

    def _on_tool_apply_callback_changed(self, *_args) -> None:  # noqa: ANN002
            widget = self.sender()
            callback = getattr(widget, "_molevia_tool_apply_callback", None)
            if callable(callback):
                callback()

    def _on_axes_action_toggled(self, checked: bool) -> None:
            box = self.sender()
            action = getattr(box, "_molevia_tool_axes_action", None)
            if action is not None:
                action.setChecked(bool(checked))

    def _sync_active_tool_area_controls(self) -> None:
            sync_names = (
                "_sync_tool_animation_controls",
                "_sync_visual_tool_area_controls",
                "_sync_crystal_tool_area_controls",
                "_sync_crystal_overlay_tool_area_controls",
                "_sync_analysis_tool_area_controls",
            )
            with self._tool_view_span("gui.tool_view.sync.total", sync_count=len(sync_names)):
                for name in sync_names:
                    sync = getattr(self, name, None)
                    if sync is None:
                        continue
                    section_key = name.removeprefix("_sync_").removesuffix("_tool_area_controls").removesuffix("_controls")
                    try:
                        with self._tool_view_span("gui.tool_view.sync.section." + section_key, sync_method=name):
                            sync()
                    except Exception:
                        continue

    def _tool_label(self, text: str, bold: bool = False) -> QtWidgets.QLabel:
            self._tool_view_count("widget_created", widget_type="QLabel", text=str(text)[:80])
            label = QtWidgets.QLabel(text)
            label.setWordWrap(True)
            if bold:
                font = label.font()
                font.setBold(True)
                label.setFont(font)
            return label

    def _workflow_tool_label(self, state: WorkflowState) -> str:
            if state in {WorkflowState.BUILDER, WorkflowState.RESULT_VIEWER, WorkflowState.CRYSTAL_VIEWER}:
                return ""
            labels = {
                WorkflowState.EMPTY: "No active workflow",
                WorkflowState.INPUT_SETUP: "Input setup tools",
                WorkflowState.TRAJECTORY_VIEWER: "Trajectory viewer tools",
            }
            return labels.get(state, "Workflow tools")

    def _create_workflow_tool_region(self, state: WorkflowState) -> None:
            label_text = self._workflow_tool_label(state)
            if not label_text:
                return
            title = self._tool_label(label_text, bold=True)
            title.setObjectName("workflow_tools_title_label")
            title.setProperty("workflow_state", state.value)
            self._tool_target_layout().addWidget(title)

    def _tool_target_layout(self) -> QtWidgets.QVBoxLayout:
            layout = getattr(self, "_tool_workflow_layout", None)
            if layout is not None:
                return layout
            return self.tool_area_layout

    def _tool_target_parent(self) -> QtWidgets.QWidget:
            parent = getattr(self, "_tool_workflow_container", None)
            if parent is not None:
                return parent
            return self.tool_area_widget

    def _workflow_tool_button_object_name(self, text: str, *, prefix: str = "workflow_tool_button") -> str:
            import re

            slug = re.sub(r"[^0-9A-Za-z_]+", "_", str(text or "").strip()).strip("_").lower()
            return f"{prefix}_{slug or 'action'}"

    def _invoke_workflow_tool_button_callback(
            self,
            callback,  # noqa: ANN001
            *,
            action_name: str,
            modal_launch_candidate: bool,
        ) -> None:
            if not modal_launch_candidate:
                callback()
                return

            def run_deferred() -> None:
                try:
                    from molecule_editor.core.performance import ux_trace_enabled
                    from molecule_editor.core.ux_responsiveness import (
                        ux_input_accepted,
                        ux_input_first_feedback,
                        ux_input_settled,
                        ux_input_state_commit,
                        ux_input_transaction,
                    )
                except Exception:
                    callback()
                    return
                if not ux_trace_enabled():
                    callback()
                    return
                state = getattr(self, "_tool_workflow_state", None)
                try:
                    state_value = state.value if state is not None else ""
                except Exception:
                    state_value = str(state or "")
                with ux_input_transaction(
                    "tool_button_modal_launch",
                    input_name=action_name,
                    input_category="discrete",
                    action_name=action_name,
                    workflow_tool_button=True,
                    modal_launch_candidate=True,
                    workflow_state=state_value,
                    source="workflow_tool_button_deferred_callback",
                ) as context:
                    ux_input_accepted(surface="workflow_tool_button_deferred_callback")
                    callback()
                    if "first_feedback" not in context.phase_times:
                        ux_input_first_feedback(surface="workflow_tool_button_deferred_callback_returned", modal_feedback_missing=True)
                    ux_input_state_commit(surface="workflow_tool_button_deferred_callback")
                    ux_input_settled(surface="workflow_tool_button_deferred_callback")

            QtCore.QTimer.singleShot(0, run_deferred)

    def _mark_workflow_tool_button(
            self,
            button: QtWidgets.QPushButton,
            *,
            text: str,
            action_name: str | None = None,
            action_attr: str | None = None,
            modal_launch_candidate: bool | None = None,
        ) -> None:
            if not button.objectName():
                button.setObjectName(self._workflow_tool_button_object_name(action_name or text))
            button.setProperty("molevia_workflow_tool_button", True)
            button.setProperty("molevia_action_name", action_name or text)
            if action_attr:
                button.setProperty("molevia_action_attr", action_attr)
            state = getattr(self, "_tool_workflow_state", None)
            if state is not None:
                try:
                    button.setProperty("workflow_state", state.value)
                except Exception:
                    button.setProperty("workflow_state", str(state))
            if modal_launch_candidate is None:
                modal_launch_candidate = str(text or action_name or "").strip().endswith(("...", "…"))
            button.setProperty("molevia_modal_launch_candidate", bool(modal_launch_candidate))

    def _button(self, text: str, callback, *, icon_id: str | None = None) -> QtWidgets.QPushButton:  # noqa: ANN001
            self._tool_view_count("widget_created", widget_type="QPushButton", text=str(text)[:80])
            self._tool_view_count("button_created", widget_type="QPushButton", text=str(text)[:80])
            button = QtWidgets.QPushButton(text)
            button.setMinimumWidth(0)
            button.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Fixed)
            if icon_id:
                apply_icon_to_button(button, icon_id)
            if not button.toolTip():
                self._defer_tool_widget_detail(button, target="tooltip", value=text, detail_key=f"button.tooltip:{text}")
            if not button.accessibleName():
                button.setAccessibleName(text)
            if not button.accessibleDescription():
                self._defer_tool_widget_detail(button, target="accessible_description", value=text, detail_key=f"button.accessible:{text}")
            callback_name = getattr(callback, "__name__", "")
            modal_candidate = str(text or "").strip().endswith(("...", "…")) or callback_name.startswith(("show_", "_show_"))
            self._mark_workflow_tool_button(button, text=text, action_name=text, modal_launch_candidate=modal_candidate)
            set_tool_callback(
                button,
                callback,
                action_name=text,
                modal_launch_candidate=modal_candidate,
            )
            click_slot = self._on_workflow_tool_button_clicked if hasattr(self, "sender") else partial(invoke_stored_tool_button_callback, self, button)
            self._connect_tool_signal_once(
                button,
                "clicked",
                button.clicked,
                click_slot,
                key="workflow_tool_button.clicked",
                widget_type="QPushButton",
                text=str(text)[:80],
            )
            return button

    def _action_button(self, action_attr: str, text: str | None = None, *, icon_id: str | None = None) -> QtWidgets.QPushButton:
            action = getattr(self, action_attr, None)
            label = text or action.text().replace("&", "").split("\t", 1)[0] if action is not None else (text or action_attr)
            button = self._button(label, action.trigger if action is not None else (lambda: None), icon_id=icon_id or (str(action.property("molevia_icon_id")) if action is not None and action.property("molevia_icon_id") else None))
            self._mark_workflow_tool_button(
                button,
                text=label,
                action_name=label,
                action_attr=action_attr,
                modal_launch_candidate=str(label or "").strip().endswith(("...", "…")) or "dialog" in str(action_attr).lower() or "setup" in str(action_attr).lower(),
            )
            if action is not None:
                button.setEnabled(action.isEnabled())
                if action.toolTip():
                    self._defer_tool_widget_detail(button, target="tooltip", value=action.toolTip(), detail_key=f"action.tooltip:{action_attr}")
                if action.statusTip():
                    self._defer_tool_widget_detail(button, target="status_tip", value=action.statusTip(), detail_key=f"action.status:{action_attr}")
            return button

    def _tool_section(
            self,
            title: str,
            section_key: str,
            *,
            expanded: bool = True,
            icon_id: str | None = None,
        ) -> QtWidgets.QVBoxLayout:
            requested_default = bool(expanded)
            expanded = self._resolve_tool_section_expanded(section_key, requested_default)
            state_key = self._current_tool_section_state_key(section_key)
            with self._tool_view_span(
                "gui.tool_view.build.section." + str(section_key),
                section_key=section_key,
                title=title,
                expanded=expanded,
                expansion_state_key=state_key,
            ):
                self._tool_view_count("widget_created", widget_type="ToolSection", section_key=section_key, title=title)
                self._tool_view_count("section_created", widget_type="ToolSection", section_key=section_key, title=title, expanded=expanded)
                section = ToolSection(title, section_key, expanded=expanded, parent=self._tool_target_parent())
            section.setProperty("molevia_tool_section_state_key", state_key)
            section.setProperty("molevia_tool_section_requested_default", requested_default)
            if icon_id:
                apply_icon_to_button(section.header_button, icon_id)
            self._connect_tool_signal_once(
                section,
                "toggled",
                section.toggled,
                self._on_tool_section_toggled,
                key="tool_section.toggled",
                widget_type="ToolSection",
                section_key=section_key,
            )
            self._tool_target_layout().addWidget(section)
            return section.content_layout

    def _add_button_to_layout(
            self,
            layout: QtWidgets.QBoxLayout,
            text: str,
            callback,  # noqa: ANN001
            *,
            icon_id: str | None = None,
        ) -> QtWidgets.QPushButton:
            button = self._button(text, callback, icon_id=icon_id)
            layout.addWidget(button)
            return button

    def _add_action_button_to_layout(
            self,
            layout: QtWidgets.QBoxLayout,
            action_attr: str,
            text: str | None = None,
            *,
            icon_id: str | None = None,
        ) -> QtWidgets.QPushButton:
            button = self._action_button(action_attr, text, icon_id=icon_id)
            layout.addWidget(button)
            return button

    def _ignore_wheel_in_tool_area(self, widget: QtWidgets.QWidget) -> None:
            disable_wheel(widget)
            widget.installEventFilter(self)

    def _add_int_slider_row(
            self,
            form: QtWidgets.QFormLayout,
            label: str,
            spin: QtWidgets.QSpinBox,
        ) -> NumericSpinSlider:
            control = NumericSpinSlider(
                spinbox=spin,
                slider_factor=1,
                disable_mouse_wheel=True,
                parent=form.parentWidget(),
            )
            spin.installEventFilter(self)
            control.slider.installEventFilter(self)
            form.addRow(label, control)
            return control

    def _add_double_slider_row(
            self,
            form: QtWidgets.QFormLayout,
            label: str,
            spin: QtWidgets.QDoubleSpinBox,
            slider_min: float,
            slider_max: float,
            slider_factor: int,
        ) -> NumericSpinSlider:
            control = NumericSpinSlider(
                spinbox=spin,
                slider_min=float(slider_min),
                slider_max=float(slider_max),
                slider_factor=float(slider_factor),
                disable_mouse_wheel=True,
                parent=form.parentWidget(),
            )
            spin.installEventFilter(self)
            control.slider.installEventFilter(self)
            form.addRow(label, control)
            return control

    def _make_arrow_scale_controls(
            self,
            title: str,
            current_mode: str,
            current_absolute_scale: float,
            current_max_length: float,
            on_apply,  # noqa: ANN001
            max_absolute_scale: float,
            scale_slider_factor: int,
            max_length_limit: float,
            length_slider_factor: int,
        ) -> QtWidgets.QGroupBox:
            group = QtWidgets.QGroupBox(title)
            group.setMinimumWidth(0)
            group.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Maximum)
            form = QtWidgets.QFormLayout(group)

            mode_combo = QtWidgets.QComboBox()
            self._ignore_wheel_in_tool_area(mode_combo)
            mode_combo.addItem("現在の構造内で正規化", "normalized")
            mode_combo.addItem("絶対スケール", "absolute")
            mode_index = mode_combo.findData("absolute" if current_mode == "absolute" else "normalized")
            if mode_index >= 0:
                mode_combo.setCurrentIndex(mode_index)

            scale_spin = QtWidgets.QDoubleSpinBox()
            scale_spin.setRange(0.0, float(max_absolute_scale))
            scale_spin.setDecimals(6)
            scale_spin.setSingleStep(max(0.001, float(max_absolute_scale) / 100.0))
            scale_spin.setValue(min(float(current_absolute_scale), float(max_absolute_scale)))
            scale_spin.setEnabled(mode_combo.currentData() == "absolute")

            scale_control = self._add_double_slider_row(
                form,
                "絶対スケール",
                scale_spin,
                0.0,
                float(max_absolute_scale),
                scale_slider_factor,
            )
            scale_control.setEnabled(mode_combo.currentData() == "absolute")

            length_spin = QtWidgets.QDoubleSpinBox()
            length_spin.setRange(0.0, float(max_length_limit))
            length_spin.setDecimals(4)
            length_spin.setSingleStep(max(0.001, float(max_length_limit) / 100.0))
            length_spin.setValue(min(float(current_max_length), float(max_length_limit)))
            self._add_double_slider_row(
                form,
                "Max length",
                length_spin,
                0.0,
                float(max_length_limit),
                length_slider_factor,
            )

            def apply() -> None:
                mode = str(mode_combo.currentData() or "normalized")
                enabled = mode == "absolute"
                scale_spin.setEnabled(enabled)
                scale_control.setEnabled(enabled)
                on_apply(mode, float(scale_spin.value()), float(length_spin.value()))

            for widget, signal_name, signal in (
                (mode_combo, "currentIndexChanged", mode_combo.currentIndexChanged),
                (scale_spin, "valueChanged", scale_spin.valueChanged),
                (length_spin, "valueChanged", length_spin.valueChanged),
            ):
                setattr(widget, "_molevia_tool_apply_callback", apply)
                self._connect_tool_signal_once(
                    widget,
                    signal_name,
                    signal,
                    self._on_tool_apply_callback_changed,
                    key=f"arrow_scale.{title}.{signal_name}",
                    widget_type=type(widget).__name__,
                )

            form.insertRow(0, "Size mode", mode_combo)
            return group

    def _job_molecules_for(self, mol: Optional[Molecule]) -> List[Molecule]:
            if mol is None:
                return []
            path = mol.metadata.get("file_path") or mol.path
            job_index = mol.metadata.get("job_index")
            if job_index is None:
                return [mol]
            out = [
                m for m in self.molecules
                if (m.metadata.get("file_path") or m.path) == path
                and m.metadata.get("job_index") == job_index
            ]
            return sorted(out, key=lambda m: int(m.metadata.get("optimization_step") or m.metadata.get("irc_step") or 0))

    def _toggle_gaussian_animation(self, label: str = "Animation") -> None:
            if self._animation_timer.isActive():
                self._stop_gaussian_animation()
            else:
                self._start_gaussian_animation(label)

    def _set_gaussian_animation_settings_from_tool(self) -> None:
            if self._updating_tool_animation_controls:
                return
            mode = self._animation_playback_mode
            reverse = self._animation_reverse
            speed = self._animation_speed
            if self._tool_animation_mode_combo is not None:
                mode = str(self._tool_animation_mode_combo.currentData() or "loop")
            if self._tool_animation_reverse_box is not None:
                reverse = bool(self._tool_animation_reverse_box.isChecked())
            if self._tool_animation_speed_spin is not None:
                speed = int(self._tool_animation_speed_spin.value())
            self._set_gaussian_animation_settings(mode, reverse, speed)

    def _sync_tool_animation_controls(self) -> None:
            if self._tool_animation_button is None:
                return
            self._updating_tool_animation_controls = True
            try:
                running = self._animation_timer.isActive()
                set_text_if_changed(self._tool_animation_button, "アニメーション停止" if running else "アニメーション開始", owner=self)
                set_property_if_changed(self._tool_animation_button, "running", bool(running), owner=self)
                if self._tool_animation_mode_combo is not None:
                    set_combo_current_data_if_changed(self._tool_animation_mode_combo, self._animation_playback_mode, owner=self)
                if self._tool_animation_reverse_box is not None:
                    set_checked_if_changed(self._tool_animation_reverse_box, bool(self._animation_reverse), owner=self)
                if self._tool_animation_speed_spin is not None:
                    set_spin_value_if_changed(self._tool_animation_speed_spin, int(self._animation_speed), owner=self)
            finally:
                self._updating_tool_animation_controls = False

    def _make_gaussian_animation_controls(self, label: str) -> QtWidgets.QGroupBox:
            group = QtWidgets.QGroupBox("アニメーション")
            group.setMinimumWidth(0)
            group.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Maximum)
            form = QtWidgets.QFormLayout(group)

            button = QtWidgets.QPushButton()
            button.setMinimumWidth(0)
            button.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Fixed)
            setattr(button, "_molevia_tool_animation_label", label)
            self._connect_tool_signal_once(
                button,
                "clicked",
                button.clicked,
                self._on_gaussian_animation_button_clicked,
                key="gaussian_animation.clicked",
                widget_type="QPushButton",
            )
            self._tool_animation_button = button
            form.addRow(button)

            mode_combo = QtWidgets.QComboBox()
            self._ignore_wheel_in_tool_area(mode_combo)
            mode_combo.addItem("1回", "once")
            mode_combo.addItem("ループ", "loop")
            mode_combo.addItem("往復", "pingpong")
            self._connect_tool_signal_once(
                mode_combo,
                "currentIndexChanged",
                mode_combo.currentIndexChanged,
                self._on_gaussian_animation_settings_changed,
                key="gaussian_animation.mode",
                widget_type="QComboBox",
            )
            self._tool_animation_mode_combo = mode_combo
            form.addRow("再生モード", mode_combo)

            reverse_box = QtWidgets.QCheckBox("逆再生")
            self._connect_tool_signal_once(
                reverse_box,
                "toggled",
                reverse_box.toggled,
                self._on_gaussian_animation_settings_changed,
                key="gaussian_animation.reverse",
                widget_type="QCheckBox",
            )
            self._tool_animation_reverse_box = reverse_box
            form.addRow(reverse_box)

            speed_spin = QtWidgets.QSpinBox()
            speed_spin.setRange(1, 100)
            speed_spin.setValue(int(self._animation_speed))
            self._tool_animation_speed_spin = speed_spin
            self._add_int_slider_row(form, "再生速度", speed_spin)
            self._connect_tool_signal_once(
                speed_spin,
                "valueChanged",
                speed_spin.valueChanged,
                self._on_gaussian_animation_settings_changed,
                key="gaussian_animation.speed",
                widget_type="QSpinBox",
            )

            self._sync_tool_animation_controls()
            return group

    def _make_visual_combo(
            self,
            values,  # noqa: ANN001
            labels: dict,
            current_value: object,
            callback,  # noqa: ANN001
            object_name: str,
        ) -> QtWidgets.QComboBox:
            values = tuple(values)
            self._tool_view_count("widget_created", widget_type="QComboBox", object_name=object_name)
            combo = QtWidgets.QComboBox()
            combo.setObjectName(object_name)
            self._ignore_wheel_in_tool_area(combo)
            options = cached_combo_options(self, object_name=object_name, values=values, labels=labels)
            populate_combo_from_options(combo, options, owner=self, object_name=object_name)
            idx = combo.findData(current_value)
            if idx >= 0:
                combo.setCurrentIndex(idx)
            set_tool_callback(combo, callback, action_name=object_name)
            self._connect_tool_signal_once(
                combo,
                "currentIndexChanged",
                combo.currentIndexChanged,
                self._on_tool_combo_current_index_changed,
                key="tool_combo.currentIndexChanged",
                widget_type="QComboBox",
                object_name=object_name,
            )
            return combo

    def _current_visual_tool_molecule(self) -> Optional["Molecule"]:
            mol = getattr(self.view, "molecule", None)
            return mol

    def _visual_tool_scope(self, mol: Optional["Molecule"] = None) -> SettingScope:
            if mol is None:
                mol = self._current_visual_tool_molecule()
            resolver = getattr(self, "settings_resolver", None)
            if resolver is None:
                return SettingScope.RUNTIME
            try:
                return resolver.section_scope(mol, "visual")
            except Exception:
                return SettingScope.RUNTIME

    def _visual_tool_target(self, mol: Optional["Molecule"] = None) -> SettingsWriteTarget:
            return SettingsWriteTarget.STRUCTURE if self._visual_tool_scope(mol) is SettingScope.STRUCTURE else SettingsWriteTarget.RUNTIME

    def _visual_tool_values(self, mol: Optional["Molecule"] = None) -> dict:
            resolver = getattr(self, "settings_resolver", None)
            if resolver is None:
                return {
                    "visual.display_mode": getattr(self.view, "display_mode", DISPLAY_MODES[0]),
                    "visual.color_mode": getattr(self.view, "color_mode", COLOR_MODES[0]),
                    "visual.style_mode": getattr(self.view, "style_mode", STYLE_MODES[0]),
                    "visual.bond_order_display_mode": getattr(self.view, "bond_order_display_mode", BOND_ORDER_DISPLAY_MODES[0]),
                    "visual.atom_label_mode": getattr(self.view, "atom_label_mode", "none"),
                    "visual.outline_emphasis_enabled": getattr(self.view, "outline_emphasis_enabled", False),
                }
            try:
                return resolver.resolve_section("visual", mol)
            except Exception:
                return {}

    def _set_visual_tool_status_text(self, text: str) -> None:
            label = getattr(self, "_tool_visual_status_label", None)
            set_text_if_changed(label, text, owner=self)

    def _sync_visual_tool_area_controls(self) -> None:
            mol = self._current_visual_tool_molecule()
            values = self._visual_tool_values(mol)
            scope = self._visual_tool_scope(mol)
            override_box = getattr(self, "_tool_visual_override_box", None)
            if override_box is not None:
                set_checked_if_changed(override_box, scope is SettingScope.STRUCTURE, owner=self)
                set_enabled_if_changed(override_box, mol is not None, owner=self)
            status = "現在: この構造だけ" if scope is SettingScope.STRUCTURE else "現在: 全体設定に追従"
            if mol is None:
                status = "現在: 対象外"
            self._set_visual_tool_status_text(status)
            for attr, key in (
                ("_tool_visual_display_combo", "visual.display_mode"),
                ("_tool_visual_color_combo", "visual.color_mode"),
                ("_tool_visual_style_combo", "visual.style_mode"),
                ("_tool_visual_bond_combo", "visual.bond_order_display_mode"),
                ("_tool_visual_label_combo", "visual.atom_label_mode"),
            ):
                combo = getattr(self, attr, None)
                if combo is None:
                    continue
                set_combo_current_data_if_changed(combo, values.get(key), owner=self)
                set_enabled_if_changed(combo, mol is not None, owner=self)
            outline_box = getattr(self, "_tool_visual_outline_box", None)
            if outline_box is not None:
                set_checked_if_changed(outline_box, bool(values.get("visual.outline_emphasis_enabled", False)), owner=self)
                set_enabled_if_changed(outline_box, mol is not None, owner=self)
            reset_button = getattr(self, "_tool_visual_reset_button", None)
            if reset_button is not None:
                set_enabled_if_changed(reset_button, mol is not None, owner=self)

    def _apply_visual_tool_setting(self, key: str, value: object) -> None:
            mol = self._current_visual_tool_molecule()
            if mol is None:
                return
            writer = getattr(self, "settings_writer", None)
            if writer is None:
                return
            target = self._visual_tool_target(mol)
            try:
                normalized = writer.write(key, value, target=target, molecule=mol if target is SettingsWriteTarget.STRUCTURE else None)
            except Exception as exc:
                self.statusBar().showMessage(f"表示設定を変更できません: {exc}", 5000)
                return
            if hasattr(self, "_apply_visual_setting_to_view"):
                self._apply_visual_setting_to_view(key, normalized)
            self._sync_visual_tool_area_controls()
            if target is SettingsWriteTarget.STRUCTURE:
                self.statusBar().showMessage("この構造の表示設定を更新しました", 2500)
            else:
                self.statusBar().showMessage("全体表示設定を更新しました", 2500)

    def _toggle_visual_structure_override(self, checked: bool) -> None:
            mol = self._current_visual_tool_molecule()
            if mol is None:
                return
            writer = getattr(self, "settings_writer", None)
            if writer is None:
                return
            try:
                if bool(checked):
                    writer.enable_structure_override_from_runtime(mol, "visual", preserve_existing=True)
                    message = "表示設定の個別設定を有効にしました"
                else:
                    writer.disable_structure_override(mol, "visual")
                    message = "表示設定を全体設定に追従させました"
            except Exception as exc:
                self.statusBar().showMessage(f"表示設定の適用元を変更できません: {exc}", 5000)
                return
            if hasattr(self, "_apply_visual_settings_for_molecule"):
                self._apply_visual_settings_for_molecule(mol)
            self._sync_visual_tool_area_controls()
            self.statusBar().showMessage(message, 3000)

    def _reset_visual_tool_section_to_persistent(self) -> None:
            mol = self._current_visual_tool_molecule()
            if mol is None:
                return
            writer = getattr(self, "settings_writer", None)
            if writer is None:
                return
            target = self._visual_tool_target(mol)
            try:
                writer.reset_section_to_persistent("visual", target=target, molecule=mol if target is SettingsWriteTarget.STRUCTURE else None)
            except Exception as exc:
                self.statusBar().showMessage(f"表示設定を既定値に戻せません: {exc}", 5000)
                return
            if hasattr(self, "_apply_visual_settings_for_molecule"):
                self._apply_visual_settings_for_molecule(mol)
            self._sync_visual_tool_area_controls()
            if target is SettingsWriteTarget.STRUCTURE:
                self.statusBar().showMessage("この構造の表示設定を起動時既定値に戻しました", 3000)
            else:
                self.statusBar().showMessage("全体表示設定を起動時既定値に戻しました", 3000)


    def _current_crystal_tool_molecule(self) -> Optional["Molecule"]:
            mol = getattr(self.view, "molecule", None)
            return mol if mol is not None and self._is_crystal_molecule(mol) else None

    def _crystal_tool_scope(self, mol: Optional["Molecule"] = None) -> SettingScope:
            if mol is None:
                mol = self._current_crystal_tool_molecule()
            resolver = getattr(self, "settings_resolver", None)
            if resolver is None:
                return SettingScope.RUNTIME
            try:
                return resolver.section_scope(mol, "crystal")
            except Exception:
                return SettingScope.RUNTIME

    def _crystal_tool_target(self, mol: Optional["Molecule"] = None) -> SettingsWriteTarget:
            return SettingsWriteTarget.STRUCTURE if self._crystal_tool_scope(mol) is SettingScope.STRUCTURE else SettingsWriteTarget.RUNTIME

    def _crystal_tool_values(self, mol: Optional["Molecule"] = None) -> dict:
            resolver = getattr(self, "settings_resolver", None)
            if resolver is None:
                return {
                    "crystal.display_mode": getattr(mol, "metadata", {}).get("crystal_display_mode", "asymmetric") if mol is not None else "asymmetric",
                    "crystal.packing_range": getattr(mol, "metadata", {}).get("crystal_cell_ranges", None) if mol is not None else None,
                    "crystal.raw_asu_symmetry_expansion": bool(getattr(mol, "metadata", {}).get("crystal_raw_symmetry_expansion", False)) if mol is not None else False,
                }
            try:
                return resolver.resolve_section("crystal", mol)
            except Exception:
                return {}

    def _set_crystal_tool_status_text(self, text: str) -> None:
            label = getattr(self, "_tool_crystal_status_label", None)
            set_text_if_changed(label, text, owner=self)

    def _crystal_display_mode_options(self) -> tuple[list[str], dict[str, str]]:
            labels = dict(CRYSTAL_VIEW_LABELS)
            labels.setdefault("packing_custom", "Packing custom")
            labels.setdefault("asu_symmetry_packing_custom", "ASU対称展開 Packing custom")
            values = [
                "asymmetric",
                "complete_asymmetric_molecules",
                "asu_symmetry",
                "unit_cell",
                "packing_1x1x1",
                "packing_2x2x2",
                "packing_3x3x3",
                "packing_custom",
                "asu_symmetry_packing_1x1x1",
                "asu_symmetry_packing_2x2x2",
                "asu_symmetry_packing_3x3x3",
                "asu_symmetry_packing_custom",
            ]
            return values, labels

    def _counts_from_crystal_values(self, values: dict) -> tuple[int, int, int]:
            try:
                from molecule_editor.gui.main_window_crystal_settings import _counts_from_range

                return _counts_from_range(values.get("crystal.packing_range"))
            except Exception:
                return (1, 1, 1)

    def _sync_crystal_tool_area_controls(self) -> None:
            mol = self._current_crystal_tool_molecule()
            values = self._crystal_tool_values(mol)
            scope = self._crystal_tool_scope(mol)
            override_box = getattr(self, "_tool_crystal_override_box", None)
            if override_box is not None:
                set_checked_if_changed(override_box, scope is SettingScope.STRUCTURE, owner=self)
                set_enabled_if_changed(override_box, mol is not None, owner=self)
            status = "現在: この構造だけ" if scope is SettingScope.STRUCTURE else "現在: 全体設定に追従"
            if mol is None:
                status = "現在: 対象外"
            self._set_crystal_tool_status_text(status)

            combo = getattr(self, "_tool_crystal_display_combo", None)
            mode = str(values.get("crystal.display_mode") or "asymmetric")
            raw = (bool(values.get("crystal.raw_asu_symmetry_expansion", False)) or str(mode).startswith("asu_symmetry"))
            if raw and not mode.startswith("asu_symmetry"):
                if mode == "packing_custom":
                    mode = "asu_symmetry_packing_custom"
                elif mode.startswith("packing_"):
                    mode = mode.replace("packing_", "asu_symmetry_packing_", 1)
                else:
                    mode = "asu_symmetry"
            if combo is not None:
                set_combo_current_data_if_changed(combo, mode, owner=self)
                set_enabled_if_changed(combo, mol is not None, owner=self)
            a, b, c = self._counts_from_crystal_values(values)
            custom_enabled = mode in {"packing_custom", "asu_symmetry_packing_custom"} and mol is not None
            for attr, value in (
                ("_tool_crystal_a_spin", a),
                ("_tool_crystal_b_spin", b),
                ("_tool_crystal_c_spin", c),
            ):
                spin = getattr(self, attr, None)
                if spin is None:
                    continue
                set_spin_value_if_changed(spin, int(value), owner=self)
                set_enabled_if_changed(spin, custom_enabled, owner=self)
            reset_button = getattr(self, "_tool_crystal_reset_button", None)
            if reset_button is not None:
                reset_button.setEnabled(mol is not None)

    def _apply_crystal_tool_mode(self, mode: str) -> None:
            mol = self._current_crystal_tool_molecule()
            if mol is None:
                return
            try:
                values = self._crystal_values_for_mode(str(mode), self._crystal_tool_values(mol).get("crystal.packing_range"))
                self._write_crystal_values_for_active_scope(mol, values)
                self._apply_crystal_display_from_values(mol, values)
            except Exception as exc:
                self.statusBar().showMessage(f"結晶表示設定を変更できません: {exc}", 5000)
                return
            label = mol.metadata.get("crystal_display_label", mode)
            self._refresh_after_crystal_view_mutation(mol, f"結晶表示を {label} に切り替えました", reset_camera=False)
            self._sync_crystal_tool_area_controls()

    def _apply_crystal_tool_counts(self) -> None:
            mol = self._current_crystal_tool_molecule()
            if mol is None:
                return
            combo = getattr(self, "_tool_crystal_display_combo", None)
            mode = str(combo.currentData()) if combo is not None and combo.currentData() else "packing_custom"
            if mode not in {"packing_custom", "asu_symmetry_packing_custom"}:
                return
            a = int(getattr(self, "_tool_crystal_a_spin").value())
            b = int(getattr(self, "_tool_crystal_b_spin").value())
            c = int(getattr(self, "_tool_crystal_c_spin").value())
            try:
                from molecule_editor.gui.main_window_crystal_settings import _range_from_counts

                packing_range = _range_from_counts(a, b, c)
                values = self._crystal_values_for_mode(mode, packing_range)
                self._write_crystal_values_for_active_scope(mol, values)
                self._apply_crystal_display_from_values(mol, values)
            except Exception as exc:
                self.statusBar().showMessage(f"パッキング範囲を変更できません: {exc}", 5000)
                return
            prefix = "ASU対称展開 Packing" if str(mode).startswith("asu_symmetry") else "Packing"
            self._refresh_after_crystal_view_mutation(mol, f"{prefix} {a}x{b}x{c}: {len(mol.atoms)} 原子を表示しました", reset_camera=True)
            self._sync_crystal_tool_area_controls()

    def _toggle_crystal_structure_override(self, checked: bool) -> None:
            mol = self._current_crystal_tool_molecule()
            if mol is None:
                return
            writer = getattr(self, "settings_writer", None)
            if writer is None:
                return
            try:
                if bool(checked):
                    writer.enable_structure_override_from_runtime(mol, "crystal", preserve_existing=True)
                    message = "結晶表示の個別設定を有効にしました"
                else:
                    writer.disable_structure_override(mol, "crystal")
                    message = "結晶表示を全体設定に追従させました"
            except Exception as exc:
                self.statusBar().showMessage(f"結晶表示の適用元を変更できません: {exc}", 5000)
                return
            self._apply_crystal_settings_for_molecule(mol, refresh_view=True, status=message)
            self._sync_crystal_tool_area_controls()

    def _reset_crystal_tool_section_to_persistent(self) -> None:
            mol = self._current_crystal_tool_molecule()
            if mol is None:
                return
            writer = getattr(self, "settings_writer", None)
            if writer is None:
                return
            target = self._crystal_tool_target(mol)
            try:
                writer.reset_section_to_persistent("crystal", target=target, molecule=mol if target is SettingsWriteTarget.STRUCTURE else None)
            except Exception as exc:
                self.statusBar().showMessage(f"結晶表示設定を既定値に戻せません: {exc}", 5000)
                return
            message = "この構造の結晶表示設定を起動時既定値に戻しました" if target is SettingsWriteTarget.STRUCTURE else "全体結晶表示設定を起動時既定値に戻しました"
            self._apply_crystal_settings_for_molecule(mol, refresh_view=True, status=message)
            self._sync_crystal_tool_area_controls()

    def _add_crystal_settings_tool_section(self, mol: "Molecule") -> None:
            section = self._tool_section("結晶表示設定", "crystal.settings", expanded=True, icon_id="unit_cell")
            header = QtWidgets.QWidget()
            header_layout = QtWidgets.QHBoxLayout(header)
            header_layout.setContentsMargins(0, 0, 0, 0)
            header_layout.setSpacing(4)
            override_box = QtWidgets.QCheckBox("個別設定を有効")
            override_box.setObjectName("crystal_scope_override_box")
            self._tool_crystal_override_box = override_box
            status_label = QtWidgets.QLabel("")
            status_label.setObjectName("crystal_scope_status_label")
            status_label.setWordWrap(True)
            self._tool_crystal_status_label = status_label
            header_layout.addWidget(override_box)
            header_layout.addWidget(status_label, 1)
            section.addWidget(header)

            form = QtWidgets.QFormLayout()
            form.setContentsMargins(0, 0, 0, 0)
            values = self._crystal_tool_values(mol)
            modes, labels = self._crystal_display_mode_options()
            mode_combo = self._make_visual_combo(modes, labels, values.get("crystal.display_mode"), self._apply_crystal_tool_mode, "crystal_display_mode_combo")
            self._tool_crystal_display_combo = mode_combo
            form.addRow("表示モード", mode_combo)

            a, b, c = self._counts_from_crystal_values(values)
            a_spin = QtWidgets.QSpinBox()
            b_spin = QtWidgets.QSpinBox()
            c_spin = QtWidgets.QSpinBox()
            for name, spin, value in (("crystal_packing_a_spin", a_spin, a), ("crystal_packing_b_spin", b_spin, b), ("crystal_packing_c_spin", c_spin, c)):
                spin.setObjectName(name)
                spin.setRange(1, 8)
                spin.setValue(int(value))
                self._ignore_wheel_in_tool_area(spin)
                self._connect_tool_signal_once(
                    spin,
                    "valueChanged",
                    spin.valueChanged,
                    self._on_crystal_tool_counts_changed,
                    key="crystal_tool_counts.valueChanged",
                    widget_type="QSpinBox",
                    object_name=name,
                )
            self._tool_crystal_a_spin = a_spin
            self._tool_crystal_b_spin = b_spin
            self._tool_crystal_c_spin = c_spin
            form.addRow("カスタム a", a_spin)
            form.addRow("カスタム b", b_spin)
            form.addRow("カスタム c", c_spin)
            section.addLayout(form)

            reset_button = QtWidgets.QPushButton("既定値に戻す")
            reset_button.setObjectName("crystal_reset_to_persistent_button")
            self._connect_tool_signal_once(reset_button, "clicked", reset_button.clicked, self._reset_crystal_tool_section_to_persistent, key="crystal_reset.clicked", widget_type="QPushButton")
            self._tool_crystal_reset_button = reset_button
            section.addWidget(reset_button)

            self._connect_tool_signal_once(override_box, "toggled", override_box.toggled, self._toggle_crystal_structure_override, key="crystal_override.toggled", widget_type="QCheckBox")
            self._sync_crystal_tool_area_controls()

    def _add_visual_tool_section(self, mol: Optional["Molecule"]) -> None:
            section = self._tool_section("表示設定", "visual.settings", expanded=True, icon_id="palette")
            header = QtWidgets.QWidget()
            header_layout = QtWidgets.QHBoxLayout(header)
            header_layout.setContentsMargins(0, 0, 0, 0)
            header_layout.setSpacing(4)
            override_box = QtWidgets.QCheckBox("個別設定を有効")
            override_box.setObjectName("visual_scope_override_box")
            self._tool_visual_override_box = override_box
            status_label = QtWidgets.QLabel("")
            status_label.setObjectName("visual_scope_status_label")
            status_label.setWordWrap(True)
            self._tool_visual_status_label = status_label
            header_layout.addWidget(override_box)
            header_layout.addWidget(status_label, 1)
            section.addWidget(header)

            form = QtWidgets.QFormLayout()
            form.setContentsMargins(0, 0, 0, 0)
            values = self._visual_tool_values(mol)
            display_combo = self._make_visual_combo(DISPLAY_MODES, DISPLAY_MODE_LABELS, values.get("visual.display_mode"), lambda value: self._apply_visual_tool_setting("visual.display_mode", value), "visual_display_mode_combo")
            color_combo = self._make_visual_combo(COLOR_MODES, COLOR_MODE_LABELS, values.get("visual.color_mode"), lambda value: self._apply_visual_tool_setting("visual.color_mode", value), "visual_color_mode_combo")
            style_combo = self._make_visual_combo(STYLE_MODES, STYLE_MODE_LABELS, values.get("visual.style_mode"), lambda value: self._apply_visual_tool_setting("visual.style_mode", value), "visual_style_mode_combo")
            bond_combo = self._make_visual_combo(BOND_ORDER_DISPLAY_MODES, BOND_ORDER_DISPLAY_MODE_LABELS, values.get("visual.bond_order_display_mode"), lambda value: self._apply_visual_tool_setting("visual.bond_order_display_mode", value), "visual_bond_order_display_mode_combo")
            label_combo = self._make_visual_combo(list(ATOM_LABEL_MODE_LABELS.keys()), ATOM_LABEL_MODE_LABELS, values.get("visual.atom_label_mode"), lambda value: self._apply_visual_tool_setting("visual.atom_label_mode", value), "visual_atom_label_mode_combo")
            self._tool_visual_display_combo = display_combo
            self._tool_visual_color_combo = color_combo
            self._tool_visual_style_combo = style_combo
            self._tool_visual_bond_combo = bond_combo
            self._tool_visual_label_combo = label_combo
            form.addRow("モデル", display_combo)
            form.addRow("カラー", color_combo)
            form.addRow("スタイル", style_combo)
            form.addRow("結合", bond_combo)
            form.addRow("ラベル", label_combo)
            section.addLayout(form)

            outline_box = QtWidgets.QCheckBox("輪郭強調")
            outline_box.setObjectName("visual_outline_emphasis_box")
            outline_box.setChecked(bool(values.get("visual.outline_emphasis_enabled", False)))
            self._connect_tool_signal_once(outline_box, "toggled", outline_box.toggled, self._on_visual_outline_toggled, key="visual_outline.toggled", widget_type="QCheckBox")
            self._tool_visual_outline_box = outline_box
            section.addWidget(outline_box)

            reset_button = QtWidgets.QPushButton("既定値に戻す")
            reset_button.setObjectName("visual_reset_to_persistent_button")
            self._connect_tool_signal_once(reset_button, "clicked", reset_button.clicked, self._reset_visual_tool_section_to_persistent, key="visual_reset.clicked", widget_type="QPushButton")
            self._tool_visual_reset_button = reset_button
            section.addWidget(reset_button)

            self._connect_tool_signal_once(override_box, "toggled", override_box.toggled, self._toggle_visual_structure_override, key="visual_override.toggled", widget_type="QCheckBox")
            self._sync_visual_tool_area_controls()

    def _molecule_from_tool_item(self, item: Optional[QtWidgets.QTreeWidgetItem]) -> Optional[Molecule]:
            if item is None:
                return None
            idx = item.data(0, QtCore.Qt.UserRole)
            if idx is None:
                return None
            try:
                return self.molecules[int(idx)]
            except Exception:
                return None

    def _add_workflow_identity_section(self, state: WorkflowState, title: str, message: str) -> QtWidgets.QVBoxLayout:
            section_key = {
                WorkflowState.BUILDER: "workflow.builder",
                WorkflowState.INPUT_SETUP: "workflow.input_setup",
                WorkflowState.RESULT_VIEWER: "workflow.result_viewer",
                WorkflowState.CRYSTAL_VIEWER: "workflow.crystal_viewer",
                WorkflowState.TRAJECTORY_VIEWER: "workflow.trajectory_viewer",
            }.get(state, "workflow.empty")
            section = self._tool_section(title, section_key, expanded=True)
            section.addWidget(self._tool_deferred_label(message, placeholder="説明を準備中…", detail_key=f"workflow.identity:{section_key}"))
            return section

    def _add_builder_workflow_sections(self, mol: Optional[Molecule]) -> None:
            # 1.1.170 removes the visible redundant builder workflow identity
            # section.  Keep the legacy section identity as a hidden marker so
            # older tests/extensions can still detect the active workflow.
            self._ensure_workflow_identity_marker("workflow.builder")
            self._add_molecule_tool_sections(mol)

    def _add_input_setup_tool_sections(self, mol: Optional[Molecule]) -> None:
            section = self._add_workflow_identity_section(
                WorkflowState.INPUT_SETUP,
                "Input setup tools",
                "Gaussian input の確認・編集・保存を行うワークフローです。",
            )
            self._add_action_button_to_layout(section, "calculation_setup_action", "計算条件を編集...", icon_id="calculation_setup")
            self._add_action_button_to_layout(section, "save_action", "input を保存", icon_id="file_save")
            self._add_action_button_to_layout(section, "structure_builder_action", "構造編集用に開く...", icon_id="structure_builder")

    def _ensure_workflow_identity_marker(self, section_key: str) -> QtWidgets.QWidget:
            object_name = f"toolSection_{section_key}"
            parent = self._tool_target_parent()
            for child in parent.findChildren(QtWidgets.QWidget):
                try:
                    if child.objectName() == object_name and bool(child.property("molevia_tool_section_marker")):
                        child.hide()
                        return child
                except RuntimeError:
                    continue
            marker = QtWidgets.QWidget(parent)
            marker.setObjectName(object_name)
            marker.setProperty("molevia_tool_section", str(section_key))
            marker.setProperty("molevia_tool_section_marker", True)
            marker.setProperty("molevia_tool_section_hidden_identity", True)
            marker.hide()
            return marker

    def _add_result_viewer_workflow_sections(self, mol: Molecule, kind: str, item: QtWidgets.QTreeWidgetItem) -> None:
            # 1.1.161 intentionally removed the visible redundant identity
            # section for result-viewer tools.  Keep a hidden compatibility
            # marker so older workflow tests/extensions that look up the
            # workflow.result_viewer section identity can still distinguish the
            # active workflow without reintroducing a visible header.
            self._ensure_workflow_identity_marker("workflow.result_viewer")
            self._add_calculation_tool_sections(mol, kind, item)

    def _add_crystal_viewer_workflow_sections(self, mol: Molecule) -> None:
            # 1.1.170 removes the visible redundant crystal-viewer workflow
            # identity section while preserving the historical section lookup
            # identity through a hidden marker.
            self._ensure_workflow_identity_marker("workflow.crystal_viewer")
            self._add_crystal_settings_tool_section(mol)
            self._add_crystal_overlay_settings_tool_section(mol)
            self._add_analysis_settings_tool_section(mol)
            self._add_crystal_tool_sections(mol)

    def _add_trajectory_viewer_tool_sections(self, mol: Optional[Molecule]) -> None:
            section = self._add_workflow_identity_section(
                WorkflowState.TRAJECTORY_VIEWER,
                "Trajectory viewer tools",
                "複数フレーム構造の再生・抽出・編集用コピー作成を行うワークフローです。",
            )
            self._add_button_to_layout(section, "トラジェクトリビューア...", self.show_trajectory_viewer_window, icon_id="trajectory")
            if mol is not None:
                self._add_button_to_layout(section, "選択フレームから編集用コピー", lambda m=mol: self.create_editable_copy_from_molecule(m, activate=True), icon_id="molecule_color")
            frame_count = 0
            if mol is not None:
                for key in ("multi_structure_count", "frame_count", "trajectory_frame_count"):
                    try:
                        frame_count = max(frame_count, int(mol.metadata.get(key, 0) or 0))
                    except Exception:
                        pass
            if frame_count > 0:
                section.addWidget(self._tool_label(f"Frames: {frame_count}"))


    def _request_tool_area_update(
            self,
            item: Optional[QtWidgets.QTreeWidgetItem] = None,
            *,
            reason: str = "",
        ) -> None:
            request_tool_area_update(self, item, reason=reason)

    def _flush_requested_tool_area_update(self) -> bool:
            return flush_requested_tool_area_update(self)

    def _cancel_requested_tool_area_update(self, *, reason: str = "") -> None:
            cancel_requested_tool_area_update(self, reason=reason)

    @_startup_trace_tool_area_update
    def _update_tool_area(self, item: Optional[QtWidgets.QTreeWidgetItem] = None) -> None:
            if item is None:
                item = self.tree.currentItem()

            mol = self._molecule_from_tool_item(item)
            state = workflow_state_for_molecule(mol)
            kind = str(item.data(0, TREE_KIND_ROLE) or "") if item is not None else ""
            expansion_scope = self._tool_section_expansion_scope(item, mol, state, kind)
            setattr(self, "_tool_section_expansion_scope_value", expansion_scope)
            build_signature = self._tool_area_build_signature(item, mol, state, kind)
            sync_signature = self._tool_area_sync_signature(item, mol, state, kind)
            build_signature_text = repr(build_signature)
            sync_signature_text = repr(sync_signature)
            detail_generation = self._begin_tool_view_deferred_details(workflow_state=state.value, tree_kind=kind)
            reset_tool_view_availability_cache(self)
            active_build_signature = getattr(self, "_tool_area_active_build_signature", None)
            build_signature_hit = active_build_signature == build_signature
            sync_signature_hit = getattr(self, "_tool_area_active_sync_signature", None) == sync_signature
            if self._tool_view_trace_enabled():
                tool_view_event(
                    "gui.tool_view.update.request",
                    workflow_state=state.value,
                    tree_kind=kind,
                    signature=build_signature_text,
                    build_signature=build_signature_text,
                    sync_signature=sync_signature_text,
                    signature_hit=build_signature_hit and sync_signature_hit,
                    build_signature_hit=build_signature_hit,
                    sync_signature_hit=sync_signature_hit,
                )
                tool_view_event(
                    "gui.tool_view.signature.evaluated",
                    workflow_state=state.value,
                    tree_kind=kind,
                    build_signature=build_signature_text,
                    sync_signature=sync_signature_text,
                    build_signature_hit=build_signature_hit,
                    sync_signature_hit=sync_signature_hit,
                )
            if build_signature_hit:
                begin_tool_view_update(self, state=state.value, kind=kind, signature=build_signature_text)
                try:
                    with self._tool_view_span(
                        "gui.tool_view.sync.total",
                        workflow_state=state.value,
                        tree_kind=kind,
                        build_signature_hit=True,
                        sync_signature_hit=sync_signature_hit,
                    ):
                        self._sync_active_tool_area_controls()
                    self._sync_structure_scope_widget()
                    self._tool_area_active_signature = build_signature
                    self._tool_area_active_sync_signature = sync_signature
                finally:
                    self._end_tool_view_deferred_details(generation=detail_generation, workflow_state=state.value, tree_kind=kind)
                    end_tool_view_update(
                        self,
                        workflow_state=state.value,
                        tree_kind=kind,
                        signature_hit=sync_signature_hit,
                        build_signature_hit=True,
                        sync_signature_hit=sync_signature_hit,
                    )
                return

            if self._try_restore_persistent_tool_area_page(state, build_signature, tree_kind=kind):
                begin_tool_view_update(self, state=state.value, kind=kind, signature=build_signature_text)
                try:
                    with self._tool_view_span(
                        "gui.tool_view.sync.total",
                        workflow_state=state.value,
                        tree_kind=kind,
                        persistent_page_hit=True,
                        build_signature_hit=True,
                        sync_signature_hit=sync_signature_hit,
                    ):
                        self._sync_active_tool_area_controls()
                    self._sync_structure_scope_widget()
                    self._tool_area_active_signature = build_signature
                    self._tool_area_active_build_signature = build_signature
                    self._tool_area_active_sync_signature = sync_signature
                finally:
                    self._end_tool_view_deferred_details(generation=detail_generation, workflow_state=state.value, tree_kind=kind)
                    end_tool_view_update(
                        self,
                        workflow_state=state.value,
                        tree_kind=kind,
                        signature_hit=sync_signature_hit,
                        build_signature_hit=True,
                        sync_signature_hit=sync_signature_hit,
                        persistent_page_hit=True,
                    )
                return

            begin_tool_view_update(self, state=state.value, kind=kind, signature=build_signature_text)
            try:
                with self._tool_view_span(
                    "gui.tool_view.build.total",
                    workflow_state=state.value,
                    tree_kind=kind,
                    signature_hit=False,
                    build_signature_hit=False,
                ):
                    self._prepare_tool_area_page(state, build_signature)
                    self._tool_area_active_signature = build_signature
                    self._tool_area_active_build_signature = build_signature
                    self._tool_area_active_sync_signature = sync_signature
                    if item is None:
                        self._tool_target_layout().addWidget(self._tool_label("アクティブな項目がありません。"))
                        self._sync_structure_scope_widget()
                        self._tool_target_layout().addStretch(1)
                        return

                    controller_key = dispatch_tool_area_sections(
                        self,
                        ToolAreaBuildContext(item=item, mol=mol, state=state, kind=kind),
                    )
                    self._tool_view_event(
                        "gui.tool_view.controller.selected",
                        controller_key=controller_key,
                        workflow_state=state.value,
                        tree_kind=kind,
                    )
                    self._sync_structure_scope_widget()
                    self._tool_target_layout().addStretch(1)
                    self._mark_tool_area_page_built()
            finally:
                self._end_tool_view_deferred_details(generation=detail_generation, workflow_state=state.value, tree_kind=kind)
                end_tool_view_update(
                    self,
                    workflow_state=state.value,
                    tree_kind=kind,
                    signature_hit=False,
                    build_signature_hit=False,
                    sync_signature_hit=False,
                )

    def _crystal_overlay_tool_values(self, mol: Optional["Molecule"] = None) -> dict:
            resolver = getattr(self, "settings_resolver", None)
            if resolver is not None:
                try:
                    return resolver.resolve_section("crystal_overlay", mol)
                except Exception:
                    pass
            return {
                "crystal_overlay.cell_visible": bool(getattr(self.view, "crystal_cell_visible", True)),
                "crystal_overlay.hbond_visible": bool(getattr(self.view, "crystal_hbond_visible", False)),
                "crystal_overlay.short_contact_visible": bool(getattr(self.view, "crystal_short_contact_visible", False)),
                "crystal_overlay.halogen_visible": bool(getattr(self.view, "crystal_halogen_visible", False)),
                "crystal_overlay.pi_visible": bool(getattr(self.view, "crystal_pi_visible", False)),
                "crystal_overlay.ch_pi_visible": bool(getattr(self.view, "crystal_ch_pi_visible", False)),
                "crystal_overlay.custom_contact_visible": bool(getattr(self.view, "crystal_custom_contact_visible", False)),
                "crystal_overlay.highlight_contact_visible": bool(getattr(self.view, "crystal_highlight_contact_visible", False)),
                "crystal_overlay.ellipsoid_visible": bool(getattr(self.view, "crystal_ellipsoid_visible", False)),
                "crystal_overlay.ellipsoid_probability": int(getattr(self.view, "crystal_ellipsoid_probability", 50)),
                "crystal_overlay.miller_plane_visible": bool(getattr(self.view, "crystal_miller_plane", None) is not None),
                "crystal_overlay.void_visible": bool(getattr(self.view, "crystal_void_visible", False)),
                "crystal_overlay.polyhedra_enabled": bool(getattr(self.view, "crystal_polyhedra_enabled", False)),
                "crystal_overlay.morphology_visible": bool(getattr(self.view, "crystal_morphology_visible", False)),
            }

    def _set_crystal_overlay_tool_status_text(self, text: str) -> None:
            label = getattr(self, "_tool_crystal_overlay_status_label", None)
            set_text_if_changed(label, text, owner=self)

    def _sync_crystal_overlay_tool_area_controls(self) -> None:
            mol = self._current_crystal_tool_molecule()
            values = self._crystal_overlay_tool_values(mol)
            try:
                scope = self._current_crystal_overlay_scope(mol)
            except Exception:
                scope = SettingScope.RUNTIME
            override_box = getattr(self, "_tool_crystal_overlay_override_box", None)
            if override_box is not None:
                set_checked_if_changed(override_box, scope is SettingScope.STRUCTURE, owner=self)
                set_enabled_if_changed(override_box, mol is not None, owner=self)
            status = "現在: この構造だけ" if scope is SettingScope.STRUCTURE else "現在: 全体設定に追従"
            if mol is None:
                status = "現在: 対象外"
            self._set_crystal_overlay_tool_status_text(status)
            boxes = getattr(self, "_tool_crystal_overlay_boxes", {}) or {}
            for key, box in list(boxes.items()):
                if box is None:
                    continue
                if key == "crystal_overlay.miller_plane_visible":
                    checked = bool(values.get(key, False)) and getattr(self.view, "crystal_miller_plane", None) is not None
                else:
                    checked = bool(values.get(key, False))
                set_checked_if_changed(box, checked, owner=self)
                set_enabled_if_changed(box, mol is not None, owner=self)
            reset_button = getattr(self, "_tool_crystal_overlay_reset_button", None)
            if reset_button is not None:
                set_enabled_if_changed(reset_button, mol is not None, owner=self)

    def _make_crystal_overlay_box(self, title: str, key: str, object_name: str) -> QtWidgets.QCheckBox:
            box = QtWidgets.QCheckBox(title)
            box.setObjectName(object_name)
            box.setProperty("molevia_setting_key", key)
            setattr(box, "_molevia_tool_setting_key", key)
            box.setChecked(bool(self._crystal_overlay_tool_values(self._current_crystal_tool_molecule()).get(key, False)))
            self._connect_tool_signal_once(
                box,
                "toggled",
                box.toggled,
                self._on_crystal_overlay_scoped_box_toggled,
                key="crystal_overlay_box.toggled",
                widget_type="QCheckBox",
                object_name=object_name,
                setting_key=key,
            )
            self._tool_crystal_overlay_boxes[key] = box
            return box

    def _add_crystal_overlay_settings_tool_section(self, mol: "Molecule") -> None:
            section = self._tool_section("結晶オーバーレイ設定", "crystal.overlay.settings", expanded=True, icon_id="overlay")
            header = QtWidgets.QWidget()
            header_layout = QtWidgets.QHBoxLayout(header)
            header_layout.setContentsMargins(0, 0, 0, 0)
            header_layout.setSpacing(4)
            override_box = QtWidgets.QCheckBox("個別設定を有効")
            override_box.setObjectName("crystal_overlay_scope_override_box")
            self._tool_crystal_overlay_override_box = override_box
            status_label = QtWidgets.QLabel("")
            status_label.setObjectName("crystal_overlay_scope_status_label")
            status_label.setWordWrap(True)
            self._tool_crystal_overlay_status_label = status_label
            header_layout.addWidget(override_box)
            header_layout.addWidget(status_label, 1)
            section.addWidget(header)

            self._tool_crystal_overlay_boxes = {}
            form = QtWidgets.QFormLayout()
            form.setContentsMargins(0, 0, 0, 0)
            for title, key, object_name in (
                ("単位胞枠", "crystal_overlay.cell_visible", "crystal_overlay_cell_visible_box"),
                ("水素結合", "crystal_overlay.hbond_visible", "crystal_overlay_hbond_visible_box"),
                ("短接触", "crystal_overlay.short_contact_visible", "crystal_overlay_short_contact_visible_box"),
                ("ハロゲン結合", "crystal_overlay.halogen_visible", "crystal_overlay_halogen_visible_box"),
                ("π–π", "crystal_overlay.pi_visible", "crystal_overlay_pi_visible_box"),
                ("C-H···π", "crystal_overlay.ch_pi_visible", "crystal_overlay_ch_pi_visible_box"),
                ("ユーザー定義contact", "crystal_overlay.custom_contact_visible", "crystal_overlay_custom_contact_visible_box"),
                ("ハイライトcontact", "crystal_overlay.highlight_contact_visible", "crystal_overlay_highlight_contact_visible_box"),
                ("熱楕円体/ADP", "crystal_overlay.ellipsoid_visible", "crystal_overlay_ellipsoid_visible_box"),
                ("Miller面", "crystal_overlay.miller_plane_visible", "crystal_overlay_miller_plane_visible_box"),
                ("Void表面", "crystal_overlay.void_visible", "crystal_overlay_void_visible_box"),
                ("Polyhedra", "crystal_overlay.polyhedra_enabled", "crystal_overlay_polyhedra_enabled_box"),
                ("BFDH形態", "crystal_overlay.morphology_visible", "crystal_overlay_morphology_visible_box"),
            ):
                form.addRow(self._make_crystal_overlay_box(title, key, object_name))
            section.addLayout(form)

            reset_button = QtWidgets.QPushButton("既定値に戻す")
            reset_button.setObjectName("crystal_overlay_reset_to_persistent_button")
            self._connect_tool_signal_once(reset_button, "clicked", reset_button.clicked, self._reset_crystal_overlay_tool_section_to_persistent, key="crystal_overlay_reset.clicked", widget_type="QPushButton")
            self._tool_crystal_overlay_reset_button = reset_button
            section.addWidget(reset_button)

            self._connect_tool_signal_once(override_box, "toggled", override_box.toggled, self._toggle_crystal_overlay_structure_override, key="crystal_overlay_override.toggled", widget_type="QCheckBox")
            self._sync_crystal_overlay_tool_area_controls()

    def _current_analysis_tool_molecule(self) -> Optional["Molecule"]:
            mol = getattr(self.view, "molecule", None)
            return mol if mol is not None and self._is_crystal_molecule(mol) else None

    def _analysis_tool_scope(self, mol: Optional["Molecule"] = None) -> SettingScope:
            if mol is None:
                mol = self._current_analysis_tool_molecule()
            getter = getattr(self, "_current_analysis_scope", None)
            if callable(getter):
                try:
                    return getter(mol)
                except Exception:
                    pass
            return SettingScope.RUNTIME

    def _analysis_tool_values(self, mol: Optional["Molecule"] = None) -> dict:
            getter = getattr(self, "_effective_analysis_settings", None)
            if callable(getter):
                try:
                    return getter(mol)
                except Exception:
                    pass
            resolver = getattr(self, "settings_resolver", None)
            if resolver is not None:
                try:
                    return resolver.resolve_section("analysis", mol)
                except Exception:
                    pass
            return {
                "analysis.xrd_wavelength": 1.5406,
                "analysis.xrd_two_theta_max": 60.0,
                "analysis.xrd_fwhm": 0.15,
                "analysis.void_probe_radius": 1.2,
                "analysis.void_grid": 28,
                "analysis.custom_contact_element1": "*",
                "analysis.custom_contact_element2": "*",
                "analysis.custom_contact_min": 0.0,
                "analysis.custom_contact_max": 4.0,
                "analysis.custom_contact_include_intra": False,
                "analysis.custom_contact_exclude_bonded": True,
                "analysis.interaction_grow_radius": 8.0,
                "analysis.interaction_grow_generations": 1,
            }

    def _set_analysis_tool_status_text(self, text: str) -> None:
            label = getattr(self, "_tool_analysis_status_label", None)
            set_text_if_changed(label, text, owner=self)

    def _set_analysis_tool_value(self, key: str, value: object) -> None:
            setter = getattr(self, "_set_analysis_scoped_setting", None)
            if callable(setter):
                setter(key, value)

    def _sync_analysis_tool_area_controls(self) -> None:
            mol = self._current_analysis_tool_molecule()
            values = self._analysis_tool_values(mol)
            scope = self._analysis_tool_scope(mol)
            override_box = getattr(self, "_tool_analysis_override_box", None)
            if override_box is not None:
                set_checked_if_changed(override_box, scope is SettingScope.STRUCTURE, owner=self)
                set_enabled_if_changed(override_box, mol is not None, owner=self)
            status = "現在: この構造だけ" if scope is SettingScope.STRUCTURE else "現在: 全体設定に追従"
            if mol is None:
                status = "現在: 対象外"
            self._set_analysis_tool_status_text(status)
            widgets = getattr(self, "_tool_analysis_widgets", {}) or {}
            for key, widget in list(widgets.items()):
                if widget is None:
                    continue
                value = values.get(key)
                if isinstance(widget, QtWidgets.QDoubleSpinBox):
                    set_spin_value_if_changed(widget, float(value), owner=self)
                elif isinstance(widget, QtWidgets.QSpinBox):
                    set_spin_value_if_changed(widget, int(value), owner=self)
                elif isinstance(widget, QtWidgets.QLineEdit):
                    set_line_text_if_changed(widget, str(value if value is not None else ""), owner=self)
                elif isinstance(widget, QtWidgets.QCheckBox):
                    set_checked_if_changed(widget, bool(value), owner=self)
                set_enabled_if_changed(widget, mol is not None, owner=self)
            reset_button = getattr(self, "_tool_analysis_reset_button", None)
            if reset_button is not None:
                set_enabled_if_changed(reset_button, mol is not None, owner=self)

    def _analysis_double_spin(self, object_name: str, key: str, low: float, high: float, decimals: int, step: float, value: object) -> QtWidgets.QDoubleSpinBox:
            self._tool_view_count("widget_created", widget_type="QDoubleSpinBox", object_name=object_name, setting_key=key)
            self._tool_view_count("spin_created", widget_type="QDoubleSpinBox", object_name=object_name, setting_key=key)
            spin = QtWidgets.QDoubleSpinBox()
            spin.setObjectName(object_name)
            spin.setRange(float(low), float(high))
            spin.setDecimals(int(decimals))
            spin.setSingleStep(float(step))
            spin.setValue(float(value))
            self._ignore_wheel_in_tool_area(spin)
            spin.setProperty("molevia_setting_key", key)
            setattr(spin, "_molevia_tool_setting_key", key)
            setattr(spin, "_molevia_tool_value_type", "float")
            self._connect_tool_signal_once(
                spin,
                "valueChanged",
                spin.valueChanged,
                self._on_analysis_spin_value_changed,
                key="analysis_float.valueChanged",
                widget_type="QDoubleSpinBox",
                setting_key=key,
            )
            self._tool_analysis_widgets[key] = spin
            return spin

    def _analysis_int_spin(self, object_name: str, key: str, low: int, high: int, value: object) -> QtWidgets.QSpinBox:
            self._tool_view_count("widget_created", widget_type="QSpinBox", object_name=object_name, setting_key=key)
            self._tool_view_count("spin_created", widget_type="QSpinBox", object_name=object_name, setting_key=key)
            spin = QtWidgets.QSpinBox()
            spin.setObjectName(object_name)
            spin.setRange(int(low), int(high))
            spin.setValue(int(value))
            self._ignore_wheel_in_tool_area(spin)
            spin.setProperty("molevia_setting_key", key)
            setattr(spin, "_molevia_tool_setting_key", key)
            setattr(spin, "_molevia_tool_value_type", "int")
            self._connect_tool_signal_once(
                spin,
                "valueChanged",
                spin.valueChanged,
                self._on_analysis_spin_value_changed,
                key="analysis_int.valueChanged",
                widget_type="QSpinBox",
                setting_key=key,
            )
            self._tool_analysis_widgets[key] = spin
            return spin

    def _analysis_line_edit(self, object_name: str, key: str, value: object) -> QtWidgets.QLineEdit:
            self._tool_view_count("widget_created", widget_type="QLineEdit", object_name=object_name, setting_key=key)
            self._tool_view_count("line_edit_created", widget_type="QLineEdit", object_name=object_name, setting_key=key)
            edit = QtWidgets.QLineEdit()
            edit.setObjectName(object_name)
            edit.setText(str(value if value is not None else ""))
            edit.setProperty("molevia_setting_key", key)
            setattr(edit, "_molevia_tool_setting_key", key)
            self._connect_tool_signal_once(
                edit,
                "editingFinished",
                edit.editingFinished,
                self._on_analysis_line_edit_finished,
                key="analysis_text.editingFinished",
                widget_type="QLineEdit",
                setting_key=key,
            )
            self._tool_analysis_widgets[key] = edit
            return edit

    def _analysis_check_box(self, title: str, object_name: str, key: str, value: object) -> QtWidgets.QCheckBox:
            self._tool_view_count("widget_created", widget_type="QCheckBox", object_name=object_name, setting_key=key)
            self._tool_view_count("checkbox_created", widget_type="QCheckBox", object_name=object_name, setting_key=key)
            box = QtWidgets.QCheckBox(title)
            box.setObjectName(object_name)
            box.setChecked(bool(value))
            box.setProperty("molevia_setting_key", key)
            setattr(box, "_molevia_tool_setting_key", key)
            self._connect_tool_signal_once(
                box,
                "toggled",
                box.toggled,
                self._on_analysis_checkbox_toggled,
                key="analysis_bool.toggled",
                widget_type="QCheckBox",
                setting_key=key,
            )
            self._tool_analysis_widgets[key] = box
            return box

    def _add_analysis_settings_tool_section(self, mol: "Molecule") -> None:
            section = self._tool_section("解析条件設定", "analysis.settings", expanded=False, icon_id="xrd")
            header = QtWidgets.QWidget()
            header_layout = QtWidgets.QHBoxLayout(header)
            header_layout.setContentsMargins(0, 0, 0, 0)
            header_layout.setSpacing(4)
            override_box = QtWidgets.QCheckBox("個別設定を有効")
            override_box.setObjectName("analysis_scope_override_box")
            self._tool_analysis_override_box = override_box
            status_label = QtWidgets.QLabel("")
            status_label.setObjectName("analysis_scope_status_label")
            status_label.setWordWrap(True)
            self._tool_analysis_status_label = status_label
            header_layout.addWidget(override_box)
            header_layout.addWidget(status_label, 1)
            section.addWidget(header)

            self._tool_analysis_widgets = {}
            values = self._analysis_tool_values(mol)
            form = QtWidgets.QFormLayout()
            form.setContentsMargins(0, 0, 0, 0)
            form.addRow("XRD λ / Å", self._analysis_double_spin("analysis_xrd_wavelength_spin", "analysis.xrd_wavelength", 0.2, 5.0, 5, 0.01, values.get("analysis.xrd_wavelength", 1.5406)))
            form.addRow("XRD波長プリセット", self._analysis_line_edit("analysis_xrd_wavelength_preset_edit", "analysis.xrd_wavelength_preset", values.get("analysis.xrd_wavelength_preset", "Cu Kα")))
            form.addRow("XRD 2θ最大値 / deg", self._analysis_double_spin("analysis_xrd_two_theta_max_spin", "analysis.xrd_two_theta_max", 5.0, 170.0, 1, 1.0, values.get("analysis.xrd_two_theta_max", 60.0)))
            form.addRow("XRD FWHM / deg", self._analysis_double_spin("analysis_xrd_fwhm_spin", "analysis.xrd_fwhm", 0.001, 5.0, 3, 0.01, values.get("analysis.xrd_fwhm", 0.15)))
            form.addRow("XRDラベル最小強度 I/%", self._analysis_double_spin("analysis_xrd_peak_label_min_intensity_spin", "analysis.xrd_peak_label_min_intensity", 0.0, 100.0, 1, 1.0, values.get("analysis.xrd_peak_label_min_intensity", 5.0)))
            form.addRow("Voidプローブ半径 / Å", self._analysis_double_spin("analysis_void_probe_radius_spin", "analysis.void_probe_radius", 0.0, 5.0, 2, 0.1, values.get("analysis.void_probe_radius", 1.2)))
            form.addRow("Voidグリッド", self._analysis_int_spin("analysis_void_grid_spin", "analysis.void_grid", 12, 96, values.get("analysis.void_grid", 28)))
            form.addRow("Voidしきい値", self._analysis_double_spin("analysis_void_threshold_spin", "analysis.void_threshold", -5.0, 5.0, 2, 0.1, values.get("analysis.void_threshold", 0.0)))
            form.addRow("Void表示スタイル", self._analysis_line_edit("analysis_void_surface_style_edit", "analysis.void_surface_style", values.get("analysis.void_surface_style", "surface")))
            form.addRow("Miller指数 hkl", self._analysis_line_edit("analysis_miller_hkl_edit", "analysis.miller_hkl", values.get("analysis.miller_hkl", "1 0 0")))
            form.addRow("多面体中心元素", self._analysis_line_edit("analysis_polyhedra_center_elements_edit", "analysis.polyhedra_center_elements", values.get("analysis.polyhedra_center_elements", "*")))
            form.addRow("多面体配位元素", self._analysis_line_edit("analysis_polyhedra_ligand_elements_edit", "analysis.polyhedra_ligand_elements", values.get("analysis.polyhedra_ligand_elements", "*")))
            form.addRow("多面体最小距離 / Å", self._analysis_double_spin("analysis_polyhedra_min_distance_spin", "analysis.polyhedra_min_distance", 0.0, 20.0, 2, 0.1, values.get("analysis.polyhedra_min_distance", 1.4)))
            form.addRow("多面体最大距離 / Å", self._analysis_double_spin("analysis_polyhedra_max_distance_spin", "analysis.polyhedra_max_distance", 0.0, 20.0, 2, 0.1, values.get("analysis.polyhedra_max_distance", 3.1)))
            form.addRow("BFDH最大 hkl", self._analysis_int_spin("analysis_morphology_max_index_spin", "analysis.morphology_max_index", 1, 8, values.get("analysis.morphology_max_index", 3)))
            form.addRow("Contact 元素1", self._analysis_line_edit("analysis_custom_contact_element1_edit", "analysis.custom_contact_element1", values.get("analysis.custom_contact_element1", "*")))
            form.addRow("Contact 元素2", self._analysis_line_edit("analysis_custom_contact_element2_edit", "analysis.custom_contact_element2", values.get("analysis.custom_contact_element2", "*")))
            form.addRow("Contact 最小 / Å", self._analysis_double_spin("analysis_custom_contact_min_spin", "analysis.custom_contact_min", 0.0, 10.0, 3, 0.1, values.get("analysis.custom_contact_min", 0.0)))
            form.addRow("Contact 最大 / Å", self._analysis_double_spin("analysis_custom_contact_max_spin", "analysis.custom_contact_max", 0.0, 10.0, 3, 0.1, values.get("analysis.custom_contact_max", 4.0)))
            form.addRow(self._analysis_check_box("分子内contactも含める", "analysis_custom_contact_include_intra_box", "analysis.custom_contact_include_intra", values.get("analysis.custom_contact_include_intra", False)))
            form.addRow(self._analysis_check_box("共有結合ペアを除外", "analysis_custom_contact_exclude_bonded_box", "analysis.custom_contact_exclude_bonded", values.get("analysis.custom_contact_exclude_bonded", True)))
            form.addRow("接触展開半径 / Å", self._analysis_double_spin("analysis_interaction_grow_radius_spin", "analysis.interaction_grow_radius", 1.0, 50.0, 1, 1.0, values.get("analysis.interaction_grow_radius", 8.0)))
            form.addRow("接触展開世代", self._analysis_int_spin("analysis_interaction_grow_generations_spin", "analysis.interaction_grow_generations", 1, 6, values.get("analysis.interaction_grow_generations", 1)))
            section.addLayout(form)

            reset_button = QtWidgets.QPushButton("既定値に戻す")
            reset_button.setObjectName("analysis_reset_to_persistent_button")
            self._connect_tool_signal_once(reset_button, "clicked", reset_button.clicked, self._reset_analysis_tool_section_to_persistent, key="analysis_reset.clicked", widget_type="QPushButton")
            self._tool_analysis_reset_button = reset_button
            section.addWidget(reset_button)

            self._connect_tool_signal_once(override_box, "toggled", override_box.toggled, self._toggle_analysis_structure_override, key="analysis_override.toggled", widget_type="QCheckBox")
            self._sync_analysis_tool_area_controls()


    def _add_molecule_tool_sections(self, mol: Optional[Molecule]) -> None:
            caps = self._document_capabilities(mol)
            if mol is not None and caps.geometry_editable:
                edit = self._tool_section("構造編集", "molecule.structure_edit", expanded=True, icon_id="edit_mode")
                self._add_action_button_to_layout(edit, "edit_mode_action", "編集モード", icon_id="edit_mode")
                self._add_action_button_to_layout(edit, "build_mode_action", "構築モード", icon_id="structure_builder")
                self._add_action_button_to_layout(edit, "change_bond_action", "結合...", icon_id="bond")
                self._add_action_button_to_layout(edit, "infer_bond_orders_action", "結合次数を自動判定...", icon_id="bond")
                self._add_action_button_to_layout(edit, "change_distance_action", "結合長...", icon_id="measure")
                self._add_action_button_to_layout(edit, "change_angle_action", "結合角...", icon_id="measure")
                self._add_action_button_to_layout(edit, "change_dihedral_action", "二面角...", icon_id="measure")
                self._add_action_button_to_layout(edit, "translate_selected_action", "選択原子を並進...", icon_id="transform")
                self._add_action_button_to_layout(edit, "rotate_selected_action", "選択原子を回転...", icon_id="transform")
                self._add_action_button_to_layout(edit, "rotate_bond_axis_action", "結合軸回転...", icon_id="transform")

            title = "分子編集・計算" if mol is not None else "基本操作"
            common = self._tool_section(title, "molecule.common", expanded=True, icon_id="structure_builder")
            self._add_action_button_to_layout(common, "structure_builder_action", "構造ビルダー...", icon_id="structure_builder")
            self._add_action_button_to_layout(common, "quick_clean_action", "クイッククリーニング", icon_id="quick_clean")
            self._add_action_button_to_layout(common, "calculation_setup_action", "計算をセットアップ...", icon_id="calculation_setup")

            selection = self._tool_section("選択・表示", "molecule.selection", expanded=True, icon_id="selection_all")
            self._add_action_button_to_layout(selection, "select_component_action", "選択原子を含むパーツを選択", icon_id="selection_all")
            self._add_action_button_to_layout(selection, "center_view_action", "表示を中心に合わせる", icon_id="center_view")
            axes_box = QtWidgets.QCheckBox("軸を表示")
            axes_action = getattr(self, "axes_action", None)
            if axes_action is not None:
                axes_box.setChecked(bool(axes_action.isChecked()))
                axes_box.setEnabled(bool(axes_action.isEnabled()))
                setattr(axes_box, "_molevia_tool_axes_action", axes_action)
                self._connect_tool_signal_once(axes_box, "toggled", axes_box.toggled, self._on_axes_action_toggled, key="axes_action.toggled", widget_type="QCheckBox")
            selection.addWidget(axes_box)

            advanced = self._tool_section("詳細な構築補助", "molecule.advanced_build", expanded=False, icon_id="settings")
            self._add_action_button_to_layout(advanced, "quick_clean_settings_action", "クイッククリーニング設定...", icon_id="settings")
            self._add_action_button_to_layout(advanced, "add_missing_hydrogens_action", "不足水素を追加", icon_id="add_hydrogen")
            self._add_action_button_to_layout(advanced, "relayout_hydrogens_action", "水素を再配置", icon_id="hydrogen_layout")
            self._add_action_button_to_layout(advanced, "generate_3d_action", "3D構造を生成", icon_id="generate_3d")
            self._add_action_button_to_layout(advanced, "conformer_search_action", "配座探索...", icon_id="conformer")

    def _add_crystal_tool_sections(self, mol: Molecule) -> None:
            common = self._tool_section("結晶表示・操作", "crystal.common", expanded=True, icon_id="unit_cell")
            self._add_action_button_to_layout(common, "crystal_packing_display_action", "パッキング表示 ON/OFF...", icon_id="unit_cell")
            self._add_button_to_layout(common, "選択分子を全体表示", self.show_selected_crystal_molecule_complete, icon_id="molecule_color")
            self._add_button_to_layout(common, "選択分子の周囲を表示...", self.show_selected_crystal_environment, icon_id="contact_grow")

            cell_box = QtWidgets.QCheckBox("単位胞枠")
            cell_box.setChecked(bool(self._crystal_overlay_tool_values(mol).get("crystal_overlay.cell_visible", True)))
            cell_box.setProperty("molevia_setting_key", "crystal_overlay.cell_visible")
            setattr(cell_box, "_molevia_tool_setting_key", "crystal_overlay.cell_visible")
            self._connect_tool_signal_once(cell_box, "toggled", cell_box.toggled, self._on_crystal_overlay_scoped_box_toggled, key="crystal_overlay.cell_visible", widget_type="QCheckBox")
            common.addWidget(cell_box)
            color_box = QtWidgets.QCheckBox("分子単位で色分け")
            color_box.setChecked(bool(mol.metadata.get("crystal_color_by_molecule", False)))
            self._connect_tool_signal_once(color_box, "toggled", color_box.toggled, self._set_crystal_color_by_molecule, key="crystal_color_by_molecule.toggled", widget_type="QCheckBox")
            common.addWidget(color_box)

            interactions = self._tool_section("相互作用表示", "crystal.interactions", expanded=True, icon_id="hbond")
            for title, attr, layer in (
                ("水素結合", "crystal_hbond_visible", "hbond"),
                ("短接触", "crystal_short_contact_visible", "short_contact"),
                ("ハロゲン結合", "crystal_halogen_visible", "halogen"),
                ("π–π", "crystal_pi_visible", "pi"),
                ("C-H···π", "crystal_ch_pi_visible", "ch_pi"),
            ):
                box = QtWidgets.QCheckBox(title)
                key_map = {
                    "hbond": "crystal_overlay.hbond_visible",
                    "short_contact": "crystal_overlay.short_contact_visible",
                    "halogen": "crystal_overlay.halogen_visible",
                    "pi": "crystal_overlay.pi_visible",
                    "ch_pi": "crystal_overlay.ch_pi_visible",
                }
                key = key_map[layer]
                box.setChecked(bool(self._crystal_overlay_tool_values(mol).get(key, False)))
                box.setProperty("molevia_setting_key", key)
                setattr(box, "_molevia_tool_setting_key", key)
                self._connect_tool_signal_once(box, "toggled", box.toggled, self._on_crystal_overlay_scoped_box_toggled, key=f"crystal_overlay.{key}.toggled", widget_type="QCheckBox", setting_key=key)
                interactions.addWidget(box)
            self._add_button_to_layout(interactions, "相互作用一覧...", self.show_crystal_interaction_table, icon_id="contact_table")

            advanced_interactions = self._tool_section("相互作用の詳細", "crystal.advanced_interactions", expanded=False, icon_id="contact_grow")
            self._add_button_to_layout(advanced_interactions, "ユーザー定義contact...", self.show_crystal_custom_contact_dialog, icon_id="contact_table")
            self._add_button_to_layout(advanced_interactions, "接触に基づく展開...", self.show_crystal_contact_grow_dialog, icon_id="contact_grow")
            self._add_button_to_layout(advanced_interactions, "Graph-set要約...", self.show_crystal_graph_set_summary, icon_id="motif")

            analysis = self._tool_section("解析表示", "crystal.analysis", expanded=False, icon_id="miller_plane")
            ellipsoid_box = QtWidgets.QCheckBox("熱楕円体/ADP")
            ellipsoid_box.setChecked(bool(self._crystal_overlay_tool_values(mol).get("crystal_overlay.ellipsoid_visible", False)))
            ellipsoid_box.setProperty("molevia_setting_key", "crystal_overlay.ellipsoid_visible")
            setattr(ellipsoid_box, "_molevia_tool_setting_key", "crystal_overlay.ellipsoid_visible")
            self._connect_tool_signal_once(ellipsoid_box, "toggled", ellipsoid_box.toggled, self._on_crystal_overlay_scoped_box_toggled, key="crystal_overlay.ellipsoid_visible", widget_type="QCheckBox")
            analysis.addWidget(ellipsoid_box)
            self._add_button_to_layout(analysis, "熱楕円体確率...", self.show_crystal_ellipsoid_settings_dialog, icon_id="ellipsoid")
            self._add_button_to_layout(analysis, "Miller面 ON/OFF", self.toggle_crystal_miller_plane_overlay, icon_id="miller_plane")
            self._add_button_to_layout(analysis, "Void表面 ON/OFF", lambda: self._set_crystal_overlay_scoped_setting("crystal_overlay.void_visible", not bool(self._crystal_overlay_tool_values(mol).get("crystal_overlay.void_visible", False))), icon_id="void")
            self._add_button_to_layout(analysis, "Polyhedra ON/OFF", lambda: self._set_crystal_overlay_scoped_setting("crystal_overlay.polyhedra_enabled", not bool(self._crystal_overlay_tool_values(mol).get("crystal_overlay.polyhedra_enabled", False))), icon_id="polyhedra")
            self._add_button_to_layout(analysis, "粉末XRD...", self.show_crystal_powder_xrd, icon_id="xrd")
            self._add_button_to_layout(analysis, "BFDH形態 ON/OFF", lambda: self._set_crystal_overlay_scoped_setting("crystal_overlay.morphology_visible", not bool(self._crystal_overlay_tool_values(mol).get("crystal_overlay.morphology_visible", False))), icon_id="morphology")

            extraction = self._tool_section("抽出・表示補助", "crystal.extraction", expanded=False, icon_id="disorder")
            self._add_button_to_layout(extraction, "Disorder/Occupancy...", self.show_crystal_disorder_filter_dialog, icon_id="disorder")
            self._add_button_to_layout(extraction, "スライス表示...", self.show_crystal_slice_dialog, icon_id="slice")
            self._add_button_to_layout(extraction, "選択分子を通常分子として抽出", self.extract_selected_crystal_atoms, icon_id="molecule_color")
            self._add_button_to_layout(extraction, "表示中packingを通常分子として抽出", self.extract_displayed_crystal_as_molecule, icon_id="unit_cell")

    def _add_overlay_tool_sections(self, mol: Molecule) -> None:
            common = self._tool_section("重ね合わせ", "overlay.common", expanded=True, icon_id="overlay")
            layer_count = int(mol.metadata.get("overlay_layer_count") or 0)
            enabled_count = int(mol.metadata.get("overlay_enabled_structure_count") or 0)
            common.addWidget(self._tool_label(f"表示中: {enabled_count}/{layer_count} 構造"))
            self._add_button_to_layout(common, "重ね合わせマネージャ...", self.show_overlay_manager_dialog, icon_id="overlay_manager")
            diff_box = QtWidgets.QCheckBox("差分ベクトル")
            diff_box.setChecked(bool(getattr(self, "overlay_difference_vectors_action", None) and self.overlay_difference_vectors_action.isChecked()))
            self._connect_tool_signal_once(diff_box, "toggled", diff_box.toggled, self.toggle_overlay_difference_vectors, key="overlay_difference_vectors.toggled", widget_type="QCheckBox")
            common.addWidget(diff_box)

            advanced = self._tool_section("レポート・抽出", "overlay.advanced", expanded=False, icon_id="report_export")
            self._add_button_to_layout(advanced, "RMSD/差分レポート...", self.show_overlay_report_dialog, icon_id="report_export")
            self._add_button_to_layout(advanced, "通常分子として抽出", self.extract_overlay_as_molecule, icon_id="molecule_color")

    def _add_calculation_tool_sections(self, mol: Molecule, kind: str, item: QtWidgets.QTreeWidgetItem) -> None:
            job_type = str(mol.metadata.get("job_type") or "")
            common = self._tool_section("計算結果", "calculation.common", expanded=True, icon_id="result_dashboard")
            common.addWidget(self._tool_label(f"Job: {self._gaussian_job_type_label(job_type) if job_type else document_label(DocumentKind.CALCULATION)}"))
            self._add_button_to_layout(common, "統合結果ダッシュボード...", self.show_result_dashboard_window, icon_id="result_dashboard")
            availability = calculation_availability(self, mol, kind=kind)
            if bool(availability.get("has_trajectory")):
                self._add_button_to_layout(common, "トラジェクトリビューア...", self.show_trajectory_viewer_window, icon_id="trajectory")
            self._add_button_to_layout(common, "分子軌道/密度解析...", self.show_mo_analysis_window, icon_id="orbital")
            if bool(availability.get("has_property_tables")):
                self._add_button_to_layout(common, "MO/電荷/NMR tables...", self._show_property_tables_dialog, icon_id="table_export")
            if bool(availability.get("has_charges")):
                self._add_button_to_layout(common, "原子電荷一覧...", self._show_charge_population_dialog, icon_id="table_export")
                self._add_button_to_layout(common, "原子電荷ラベルを表示", self._apply_charge_labels_from_current, icon_id="palette")
            if bool(availability.get("has_dipole_vector")):
                dipole_box = QtWidgets.QCheckBox("双極子矢印")
                dipole_box.setChecked(bool(self._dipole_arrow_enabled))
                self._connect_tool_signal_once(dipole_box, "toggled", dipole_box.toggled, self._toggle_dipole_arrow, key="dipole_arrow.toggled", widget_type="QCheckBox")
                common.addWidget(dipole_box)

            spectra = self._tool_section("スペクトル・表", "calculation.spectra", expanded=True, icon_id="surface_map")
            added_spectrum_tool = False
            if bool(availability.get("has_frequencies")):
                self._add_button_to_layout(spectra, "IR spectrum...", self._show_ir_spectrum_dialog, icon_id="surface_map")
                self._add_button_to_layout(spectra, "Raman spectrum...", self._show_raman_spectrum_dialog, icon_id="surface_map")
                added_spectrum_tool = True
            if bool(availability.get("has_td_states")):
                self._add_button_to_layout(spectra, "UV-Vis / TD-DFT spectrum...", self._show_absorption_spectrum_dialog, icon_id="surface_map")
                added_spectrum_tool = True
            if bool(availability.get("has_nmr")):
                self._add_button_to_layout(spectra, "NMR shielding一覧...", self._show_nmr_table_dialog, icon_id="table_export")
                self._add_button_to_layout(spectra, "NMR shieldingラベルを表示", self._apply_nmr_labels_from_current, icon_id="palette")
                added_spectrum_tool = True
            if not added_spectrum_tool:
                spectra.addWidget(self._tool_label("この項目で利用できるスペクトル/表は未検出です。"))

            if kind.startswith("gaussian"):
                self._add_gaussian_job_tool_sections(mol, kind, item, job_type)

            advanced = self._tool_section("詳細解析・出力", "calculation.advanced", expanded=False, icon_id="settings")
            if bool(availability.get("has_orbital_records")):
                self._add_button_to_layout(advanced, "MO energy table...", self._show_mo_energy_table_dialog, icon_id="table_export")
                self._add_button_to_layout(advanced, "MO energy diagram...", self._show_mo_energy_diagram_dialog, icon_id="orbital")
            self._add_button_to_layout(advanced, "Timeline / convergence...", self._show_calculation_timeline_dialog, icon_id="result_dashboard")
            self._add_button_to_layout(advanced, "Result tables...", self._show_calculation_tables_dialog, icon_id="table_export")
            if bool(availability.get("has_property_tables")):
                self._add_button_to_layout(advanced, "Export MO/charge/NMR CSV...", self._export_property_tables_csv, icon_id="table_export")
            self._add_button_to_layout(advanced, "Export energy profile CSV...", self._export_energy_profile_csv, icon_id="table_export")
            if bool(availability.get("has_dipole_vector")):
                self._add_button_to_layout(advanced, "Dipole moment詳細...", self._show_dipole_summary_dialog, icon_id="trajectory")
            if bool(availability.get("has_cube")):
                cube_info = mol.metadata.get("cube") if isinstance(mol.metadata, dict) else None
                cube_info = cube_info if isinstance(cube_info, dict) else {}
                dataset_ids = [int(value) for value in (cube_info.get("dataset_ids") or [])]
                dataset_count = int(cube_info.get("dataset_count") or max(1, len(dataset_ids)))
                if dataset_count > 1:
                    values = tuple(range(dataset_count))
                    labels = {
                        index: (f"MO {dataset_ids[index]}" if index < len(dataset_ids) else f"Dataset {index + 1}")
                        for index in values
                    }
                    current_dataset = int(cube_info.get("active_dataset_index") or 0)
                    dataset_combo = self._make_visual_combo(
                        values,
                        labels,
                        current_dataset,
                        lambda dataset_index: CalculationBrowserToolAreaMixin._activate_cube_dataset(
                            self, mol, int(dataset_index)
                        ),
                        "cube_dataset_selector",
                    )
                    advanced.addWidget(self._tool_label("Cubeデータセット"))
                    advanced.addWidget(dataset_combo)
                self._add_button_to_layout(advanced, "Cube等値面を再表示", lambda: self.view.attach_cube(mol.cube), icon_id="volume_grid")
                self._add_button_to_layout(advanced, "Cube等値面を消去", self.view.clear_cube_display, icon_id="delete")

    def _activate_cube_dataset(self, mol: "Molecule", dataset_index: int) -> None:
            from molecule_editor.core.molecule_io import select_cube_dataset

            try:
                cube = select_cube_dataset(mol, int(dataset_index))
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, "Cubeデータセット", f"Cubeデータセットを読み込めませんでした。\n{exc}")
                return
            self.view.attach_cube(cube)
            register = getattr(self, "_register_current_cube_in_volume_manager", None)
            if callable(register):
                register(note=f"cube dataset {int(dataset_index) + 1}")
            cube_info = mol.metadata.get("cube") if isinstance(mol.metadata, dict) else {}
            active_id = cube_info.get("active_dataset_id") if isinstance(cube_info, dict) else None
            label = f"MO {active_id}" if active_id is not None else f"Dataset {int(dataset_index) + 1}"
            try:
                self.statusBar().showMessage(f"Cubeデータセット: {label}", 4000)
            except Exception:
                pass

    def _add_gaussian_job_tool_sections(self, mol: Molecule, kind: str, item: QtWidgets.QTreeWidgetItem, job_type: str) -> None:
            is_optimization_step = kind == "gaussian_step" and job_type in {"構造最適化", "TD-DFT構造最適化"}
            if job_type in {"構造最適化", "TD-DFT構造最適化", "IRC", "Scan"}:
                animation = self._tool_section("アニメーション", "calculation.animation", expanded=True, icon_id="trajectory")
                label = "Optimization" if job_type in {"構造最適化", "TD-DFT構造最適化"} else job_type
                animation.addWidget(self._make_gaussian_animation_controls(label))
                plot_label = "Energy vs scan step..." if job_type == "Scan" else "Energy vs step..."
                self._add_button_to_layout(animation, plot_label, self._show_energy_plot_dialog, icon_id="result_dashboard")

            if is_optimization_step:
                vector = self._tool_section("力ベクトル", "calculation.force_vectors", expanded=False, icon_id="trajectory")
                forces = mol.metadata.get("forces_hartree_per_bohr") or []
                force_box = QtWidgets.QCheckBox("力ベクトルを表示")
                force_box.setChecked(self._force_arrows_enabled)
                force_box.setEnabled(bool(forces))
                self._connect_tool_signal_once(force_box, "toggled", force_box.toggled, self._toggle_force_arrows, key="force_arrows.toggled", widget_type="QCheckBox")
                vector.addWidget(force_box)

                def apply_force_scale(mode: str, absolute_scale: float, max_length: float) -> None:
                    self._force_arrow_scale_mode = mode
                    self._force_arrow_absolute_scale = absolute_scale
                    self._force_arrow_max_length = max_length
                    self._apply_current_force_arrows()

                vector.addWidget(
                    self._make_arrow_scale_controls(
                        "Force arrow size",
                        self._force_arrow_scale_mode,
                        self._force_arrow_absolute_scale,
                        self._force_arrow_max_length,
                        apply_force_scale,
                        max_absolute_scale=1000.0,
                        scale_slider_factor=10,
                        max_length_limit=20.0,
                        length_slider_factor=100,
                    )
                )

            if job_type == "振動数計算":
                vibration = self._tool_section("振動アニメーション", "calculation.vibration", expanded=True, icon_id="trajectory")
                group = QtWidgets.QGroupBox("振動アニメーション設定")
                group.setMinimumWidth(0)
                group.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Maximum)
                form = QtWidgets.QFormLayout(group)
                amplitude = QtWidgets.QDoubleSpinBox()
                amplitude.setRange(0.01, 5.0)
                amplitude.setSingleStep(0.05)
                amplitude.setValue(float(mol.metadata.get("vibration_amplitude", 0.5) or 0.5))
                interval = QtWidgets.QSpinBox()
                interval.setRange(16, 2000)
                interval.setValue(int(mol.metadata.get("vibration_interval_ms", 33) or 33))
                direction_box = QtWidgets.QCheckBox("振動方向の矢印を表示")
                direction_box.setChecked(self._vibration_direction_arrows_enabled)
                freq = item.data(0, FREQUENCY_ROLE)
                direction_box.setEnabled(isinstance(freq, dict) and bool(freq.get("displacements")))
                self._connect_tool_signal_once(direction_box, "toggled", direction_box.toggled, self._toggle_vibration_direction_arrows, key="vibration_direction_arrows.toggled", widget_type="QCheckBox")

                self._add_double_slider_row(form, "Amplitude", amplitude, 0.01, 5.0, 100)
                self._add_int_slider_row(form, "Interval / ms", interval)
                form.addRow(direction_box)

                def apply_vibration_settings() -> None:
                    for jm in self._job_molecules_for(mol):
                        jm.metadata["vibration_amplitude"] = float(amplitude.value())
                        jm.metadata["vibration_interval_ms"] = int(interval.value())
                    if self._vibration_molecule is mol:
                        self._vibration_timer.setInterval(max(16, int(interval.value())))
                        self._update_vibration_direction_arrows()
                    self.statusBar().showMessage("振動設定を更新しました", 3000)

                for widget, signal_name, signal in (
                    (amplitude, "valueChanged", amplitude.valueChanged),
                    (interval, "valueChanged", interval.valueChanged),
                ):
                    setattr(widget, "_molevia_tool_apply_callback", apply_vibration_settings)
                    self._connect_tool_signal_once(
                        widget,
                        signal_name,
                        signal,
                        self._on_tool_apply_callback_changed,
                        key=f"vibration_settings.{signal_name}",
                        widget_type=type(widget).__name__,
                    )
                apply_button = QtWidgets.QPushButton("設定を適用")
                setattr(apply_button, "_molevia_tool_apply_callback", apply_vibration_settings)
                self._connect_tool_signal_once(
                    apply_button,
                    "clicked",
                    apply_button.clicked,
                    self._on_tool_apply_callback_changed,
                    key="vibration_settings.apply.clicked",
                    widget_type="QPushButton",
                )
                form.addRow(apply_button)
                vibration.addWidget(group)

                vector = self._tool_section("振動ベクトル詳細", "calculation.vibration_vectors", expanded=False, icon_id="settings")

                def apply_vibration_arrow_scale(mode: str, absolute_scale: float, max_length: float) -> None:
                    self._vibration_arrow_scale_mode = mode
                    self._vibration_arrow_absolute_scale = absolute_scale
                    self._vibration_arrow_max_length = max_length
                    self._update_vibration_direction_arrows()

                vector.addWidget(
                    self._make_arrow_scale_controls(
                        "Vibration direction arrow size",
                        self._vibration_arrow_scale_mode,
                        self._vibration_arrow_absolute_scale,
                        self._vibration_arrow_max_length,
                        apply_vibration_arrow_scale,
                        max_absolute_scale=20.0,
                        scale_slider_factor=100,
                        max_length_limit=10.0,
                        length_slider_factor=100,
                    )
                )

            if job_type in {"TD-DFT", "TD-DFT構造最適化"}:
                td = self._tool_section("TD-DFT", "calculation.td", expanded=True, icon_id="surface_map")
                self._add_button_to_layout(td, "Absorption spectrum...", self._show_absorption_spectrum_dialog, icon_id="surface_map")
