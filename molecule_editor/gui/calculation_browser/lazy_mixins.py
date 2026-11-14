from __future__ import annotations

"""Lightweight calculation-browser mixins used during MainWindow startup.

The concrete tool-area and dialog-action mixins are intentionally imported only
when one of their methods is first used.  This keeps the large calculation
browser implementation out of the MainWindow class-resolution path.
"""

from importlib import import_module
import sys
from typing import Any, Callable

from PySide6 import QtWidgets

_TOOL_MODULE = "molecule_editor.gui.calculation_browser.tool_area"
_TOOL_CLASS = "CalculationBrowserToolAreaMixin"
_ACTION_MODULE = "molecule_editor.gui.calculation_browser.actions"
_ACTION_CLASS = "CalculationBrowserDialogActionsMixin"

_TOOL_METHODS = (
    '_reset_tool_area_control_refs',
    '_ensure_tool_area_reuse_cache',
    '_move_widget_to_tool_area_cache',
    '_clear_layout_to_tool_area_cache',
    '_clear_tool_area',
    '_activate_tool_area_page',
    '_tool_area_page_built',
    '_restore_tool_area_page_controls',
    '_mark_tool_area_page_built',
    '_try_restore_persistent_tool_area_page',
    '_prepare_tool_area_page',
    '_tool_area_build_signature',
    '_tool_area_sync_signature',
    '_tool_area_signature',
    '_tool_view_trace_enabled',
    '_tool_view_span',
    '_tool_view_count',
    '_tool_view_event',
    '_begin_tool_view_deferred_details',
    '_end_tool_view_deferred_details',
    '_defer_tool_widget_detail',
    '_tool_deferred_label',
    '_connect_tool_signal_once',
    '_on_workflow_tool_button_clicked',
    '_tool_section_state_storage',
    '_tool_section_expansion_scope',
    '_current_tool_section_state_key',
    '_resolve_tool_section_expanded',
    '_on_tool_section_toggled',
    '_on_tool_combo_current_index_changed',
    '_on_gaussian_animation_button_clicked',
    '_on_gaussian_animation_settings_changed',
    '_on_crystal_tool_counts_changed',
    '_on_visual_outline_toggled',
    '_on_crystal_overlay_scoped_box_toggled',
    '_on_analysis_spin_value_changed',
    '_on_analysis_line_edit_finished',
    '_on_analysis_checkbox_toggled',
    '_on_tool_apply_callback_changed',
    '_on_axes_action_toggled',
    '_tool_label',
    '_workflow_tool_label',
    '_create_workflow_tool_region',
    '_tool_target_layout',
    '_tool_target_parent',
    '_workflow_tool_button_object_name',
    '_invoke_workflow_tool_button_callback',
    '_mark_workflow_tool_button',
    '_button',
    '_action_button',
    '_tool_section',
    '_add_button_to_layout',
    '_add_action_button_to_layout',
    '_ignore_wheel_in_tool_area',
    '_add_int_slider_row',
    '_add_double_slider_row',
    '_make_arrow_scale_controls',
    '_job_molecules_for',
    '_toggle_gaussian_animation',
    '_set_gaussian_animation_settings_from_tool',
    '_make_gaussian_animation_controls',
    '_make_visual_combo',
    '_current_visual_tool_molecule',
    '_visual_tool_scope',
    '_visual_tool_target',
    '_visual_tool_values',
    '_set_visual_tool_status_text',
    '_apply_visual_tool_setting',
    '_toggle_visual_structure_override',
    '_reset_visual_tool_section_to_persistent',
    '_current_crystal_tool_molecule',
    '_crystal_tool_scope',
    '_crystal_tool_target',
    '_crystal_tool_values',
    '_set_crystal_tool_status_text',
    '_crystal_display_mode_options',
    '_counts_from_crystal_values',
    '_apply_crystal_tool_mode',
    '_apply_crystal_tool_counts',
    '_toggle_crystal_structure_override',
    '_reset_crystal_tool_section_to_persistent',
    '_add_crystal_settings_tool_section',
    '_add_visual_tool_section',
    '_molecule_from_tool_item',
    '_add_workflow_identity_section',
    '_add_builder_workflow_sections',
    '_add_input_setup_tool_sections',
    '_ensure_workflow_identity_marker',
    '_add_result_viewer_workflow_sections',
    '_add_crystal_viewer_workflow_sections',
    '_add_trajectory_viewer_tool_sections',
    '_crystal_overlay_tool_values',
    '_set_crystal_overlay_tool_status_text',
    '_make_crystal_overlay_box',
    '_add_crystal_overlay_settings_tool_section',
    '_current_analysis_tool_molecule',
    '_analysis_tool_scope',
    '_analysis_tool_values',
    '_set_analysis_tool_status_text',
    '_set_analysis_tool_value',
    '_analysis_double_spin',
    '_analysis_int_spin',
    '_analysis_line_edit',
    '_analysis_check_box',
    '_add_analysis_settings_tool_section',
    '_add_molecule_tool_sections',
    '_add_crystal_tool_sections',
    '_add_overlay_tool_sections',
    '_add_calculation_tool_sections',
    '_add_gaussian_job_tool_sections',
)
_ACTION_METHODS = (
    '_show_energy_plot_dialog',
    '_show_calculation_timeline_dialog',
    '_export_energy_profile_csv',
    '_show_calculation_tables_dialog',
    '_start_frequency_animation',
    '_stop_frequency_animation',
    '_calculation_molecules_for',
    '_frequencies_for_current_job',
    '_td_states_for_current_job',
    '_orbital_records_for_current_molecule',
    '_property_tables_for_current_molecule',
    '_select_atom_index_from_property_table',
    '_select_orbital_index_from_property_table',
    '_show_property_tables_dialog',
    '_frequency_modes_for_current_job',
    '_td_state_models_for_current_job',
    '_select_frequency_by_index',
    '_frequency_mode_payload_by_index',
    '_select_td_state_by_index',
    '_find_tree_item_by_payload_index',
    '_frequency_scale_factor_for_current_job',
    '_show_ir_spectrum_dialog',
    '_show_raman_spectrum_dialog',
    '_show_mo_energy_table_dialog',
    '_show_mo_energy_diagram_dialog',
    '_show_charge_population_dialog',
    '_show_nmr_table_dialog',
    '_apply_charge_labels_from_current',
    '_apply_nmr_labels_from_current',
    '_export_property_tables_csv',
    '_current_dipole_vector',
    '_toggle_dipole_arrow',
    '_apply_current_dipole_arrow',
    '_show_dipole_summary_dialog',
    '_show_absorption_spectrum_dialog',
)


def _invoke(owner: object, module_name: str, class_name: str, method_name: str, *args: Any, **kwargs: Any) -> Any:
    module = import_module(module_name)
    mixin = getattr(module, class_name)
    return getattr(mixin, method_name)(owner, *args, **kwargs)


def _forwarder(module_name: str, class_name: str, method_name: str) -> Callable[..., Any]:
    def forwarded(self: object, *args: Any, **kwargs: Any) -> Any:
        return _invoke(self, module_name, class_name, method_name, *args, **kwargs)

    forwarded.__name__ = method_name
    forwarded.__qualname__ = method_name
    forwarded.__doc__ = f"Lazily dispatch to {module_name}.{class_name}.{method_name}."
    return forwarded


class LazyCalculationBrowserToolAreaMixin:
    """Proxy tool-area methods without importing the concrete implementation."""

    _TOOL_AREA_CONTROL_ATTRS = (
        "_tool_animation_button", "_tool_animation_mode_combo",
        "_tool_animation_reverse_box", "_tool_animation_speed_spin",
        "_tool_visual_override_box", "_tool_visual_status_label",
        "_tool_visual_display_combo", "_tool_visual_color_combo",
        "_tool_visual_style_combo", "_tool_visual_bond_combo",
        "_tool_visual_label_combo", "_tool_visual_outline_box",
        "_tool_visual_reset_button", "_tool_crystal_override_box",
        "_tool_crystal_status_label", "_tool_crystal_display_combo",
        "_tool_crystal_a_spin", "_tool_crystal_b_spin", "_tool_crystal_c_spin",
        "_tool_crystal_reset_button", "_tool_crystal_overlay_override_box",
        "_tool_crystal_overlay_status_label", "_tool_crystal_overlay_reset_button",
        "_tool_crystal_overlay_boxes", "_tool_analysis_override_box",
        "_tool_analysis_status_label", "_tool_analysis_reset_button",
        "_tool_analysis_widgets",
    )

    def _show_empty_tool_area_placeholder(self) -> None:
        layout = getattr(self, "tool_area_layout", None)
        if layout is None:
            return
        marker = getattr(self, "_lazy_empty_tool_area_label", None)
        if marker is None:
            marker = QtWidgets.QLabel("ファイルを開くと、この領域に操作ツールが表示されます。")
            marker.setWordWrap(True)
            marker.setObjectName("lazy_empty_tool_area_placeholder")
            self._lazy_empty_tool_area_label = marker
        if layout.indexOf(marker) < 0:
            while layout.count():
                item = layout.takeAt(0)
                widget = item.widget()
                if widget is not None and widget is not marker:
                    widget.hide()
                    widget.setParent(getattr(self, "tool_area_widget", None))
            layout.addWidget(marker)
            layout.addStretch(1)
        marker.show()


    def _sync_tool_animation_controls(self) -> None:
        if _TOOL_MODULE in sys.modules:
            _invoke(self, _TOOL_MODULE, _TOOL_CLASS, "_sync_tool_animation_controls")

    def _sync_active_tool_area_controls(self) -> None:
        if _TOOL_MODULE in sys.modules:
            _invoke(self, _TOOL_MODULE, _TOOL_CLASS, "_sync_active_tool_area_controls")

    def _sync_visual_tool_area_controls(self, *args: Any, **kwargs: Any) -> None:
        if _TOOL_MODULE in sys.modules:
            _invoke(self, _TOOL_MODULE, _TOOL_CLASS, "_sync_visual_tool_area_controls", *args, **kwargs)

    def _sync_crystal_tool_area_controls(self, *args: Any, **kwargs: Any) -> None:
        if _TOOL_MODULE in sys.modules:
            _invoke(self, _TOOL_MODULE, _TOOL_CLASS, "_sync_crystal_tool_area_controls", *args, **kwargs)

    def _sync_crystal_overlay_tool_area_controls(self, *args: Any, **kwargs: Any) -> None:
        if _TOOL_MODULE in sys.modules:
            _invoke(self, _TOOL_MODULE, _TOOL_CLASS, "_sync_crystal_overlay_tool_area_controls", *args, **kwargs)

    def _sync_analysis_tool_area_controls(self, *args: Any, **kwargs: Any) -> None:
        if _TOOL_MODULE in sys.modules:
            _invoke(self, _TOOL_MODULE, _TOOL_CLASS, "_sync_analysis_tool_area_controls", *args, **kwargs)

    def _request_tool_area_update(self, item=None, *, reason: str = "") -> None:  # noqa: ANN001
        if item is None:
            tree = getattr(self, "tree", None)
            item = tree.currentItem() if tree is not None else None
        if item is None and _TOOL_MODULE not in sys.modules:
            self._show_empty_tool_area_placeholder()
            return
        _invoke(self, _TOOL_MODULE, _TOOL_CLASS, "_request_tool_area_update", item, reason=reason)

    def _update_tool_area(self, item=None) -> None:  # noqa: ANN001
        if item is None:
            tree = getattr(self, "tree", None)
            item = tree.currentItem() if tree is not None else None
        if item is None and _TOOL_MODULE not in sys.modules:
            self._show_empty_tool_area_placeholder()
            return
        _invoke(self, _TOOL_MODULE, _TOOL_CLASS, "_update_tool_area", item)

    def _flush_requested_tool_area_update(self) -> bool:
        if _TOOL_MODULE not in sys.modules:
            return False
        return bool(_invoke(self, _TOOL_MODULE, _TOOL_CLASS, "_flush_requested_tool_area_update"))

    def _cancel_requested_tool_area_update(self, *, reason: str = "") -> None:
        if _TOOL_MODULE not in sys.modules:
            return
        _invoke(self, _TOOL_MODULE, _TOOL_CLASS, "_cancel_requested_tool_area_update", reason=reason)


class LazyCalculationBrowserDialogActionsMixin:
    """Proxy calculation-dialog actions until the action is triggered."""

    def _advance_frequency_animation(self) -> None:
        _invoke(self, _ACTION_MODULE, _ACTION_CLASS, "_advance_frequency_animation")


for _name in _TOOL_METHODS:
    setattr(LazyCalculationBrowserToolAreaMixin, _name, _forwarder(_TOOL_MODULE, _TOOL_CLASS, _name))
for _name in _ACTION_METHODS:
    setattr(LazyCalculationBrowserDialogActionsMixin, _name, _forwarder(_ACTION_MODULE, _ACTION_CLASS, _name))
