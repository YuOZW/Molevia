from __future__ import annotations

"""Lazy dispatchers for crystal GUI dialog mixins.

The concrete dialog mixins intentionally stay in their original modules, but
MainWindow no longer imports them during startup.  Each forwarding method imports
its target module only when the associated action is invoked.
"""

from importlib import import_module
from typing import Any


def _invoke_crystal_dialog_mixin(
    target: object,
    module_name: str,
    class_name: str,
    method_name: str,
    *args: Any,
    **kwargs: Any,
) -> Any:
    module = import_module(module_name)
    mixin = getattr(module, class_name)
    method = getattr(mixin, method_name)
    return method(target, *args, **kwargs)


class LazyCrystalDialogMixin:
    def show_crystal_interaction_dock(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.dock_actions", "CrystalDockActionsMixin", "show_crystal_interaction_dock", *args, **kwargs)

    def show_crystal_motif_search_report(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.dock_actions", "CrystalDockActionsMixin", "show_crystal_motif_search_report", *args, **kwargs)

    def _current_crystal_interactions(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.dock_actions", "CrystalDockActionsMixin", "_current_crystal_interactions", *args, **kwargs)

    def _apply_crystal_contact_highlight_plan(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.dock_actions", "CrystalDockActionsMixin", "_apply_crystal_contact_highlight_plan", *args, **kwargs)

    def show_crystal_disorder_filter_dialog(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.disorder_dialogs", "CrystalDisorderDialogsMixin", "show_crystal_disorder_filter_dialog", *args, **kwargs)

    def _make_disorder_multi_list(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.disorder_dialogs", "CrystalDisorderDialogsMixin", "_make_disorder_multi_list", *args, **kwargs)

    def _set_disorder_item_selected(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.disorder_dialogs", "CrystalDisorderDialogsMixin", "_set_disorder_item_selected", *args, **kwargs)

    def _merge_disorder_candidates_with_selection(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.disorder_dialogs", "CrystalDisorderDialogsMixin", "_merge_disorder_candidates_with_selection", *args, **kwargs)

    def _make_disorder_group_list(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.disorder_dialogs", "CrystalDisorderDialogsMixin", "_make_disorder_group_list", *args, **kwargs)

    def _disorder_filter_is_unrestricted(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.disorder_dialogs", "CrystalDisorderDialogsMixin", "_disorder_filter_is_unrestricted", *args, **kwargs)

    def _selected_disorder_values(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.disorder_dialogs", "CrystalDisorderDialogsMixin", "_selected_disorder_values", *args, **kwargs)

    def show_crystal_powder_xrd(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.analysis_dialogs", "CrystalAnalysisDialogsMixin", "show_crystal_powder_xrd", *args, **kwargs)

    def show_crystal_void_options_dialog(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.analysis_dialogs", "CrystalAnalysisDialogsMixin", "show_crystal_void_options_dialog", *args, **kwargs)

    def show_crystal_packing_comparison(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.analysis_dialogs", "CrystalAnalysisDialogsMixin", "show_crystal_packing_comparison", *args, **kwargs)

    def _show_text_dialog(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.analysis_dialogs", "CrystalAnalysisDialogsMixin", "_show_text_dialog", *args, **kwargs)

    def _show_crystal_text_dialog(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.metadata_dialogs", "CrystalMetadataDialogsMixin", "_show_crystal_text_dialog", *args, **kwargs)

    def show_crystal_read_warnings(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.metadata_dialogs", "CrystalMetadataDialogsMixin", "show_crystal_read_warnings", *args, **kwargs)

    def show_crystal_metadata_dialog(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.metadata_dialogs", "CrystalMetadataDialogsMixin", "show_crystal_metadata_dialog", *args, **kwargs)

    def show_crystal_packing_display_dialog(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.packing_dialogs", "CrystalPackingDialogsMixin", "show_crystal_packing_display_dialog", *args, **kwargs)

    def _restore_asymmetric_after_packing(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.packing_dialogs", "CrystalPackingDialogsMixin", "_restore_asymmetric_after_packing", *args, **kwargs)

    def _set_packing_action_checked(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.packing_dialogs", "CrystalPackingDialogsMixin", "_set_packing_action_checked", *args, **kwargs)

    def apply_crystal_packing_preset(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.packing_dialogs", "CrystalPackingDialogsMixin", "apply_crystal_packing_preset", *args, **kwargs)

    def show_crystal_shell_grow_dialog(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.packing_dialogs", "CrystalPackingDialogsMixin", "show_crystal_shell_grow_dialog", *args, **kwargs)

    def save_current_crystal_packing_state(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.packing_dialogs", "CrystalPackingDialogsMixin", "save_current_crystal_packing_state", *args, **kwargs)

    def restore_current_crystal_packing_state(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.packing_dialogs", "CrystalPackingDialogsMixin", "restore_current_crystal_packing_state", *args, **kwargs)

    def view_crystal_along_axis(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.packing_dialogs", "CrystalPackingDialogsMixin", "view_crystal_along_axis", *args, **kwargs)

    def show_crystallographic_view_dialog(self, *args: Any, **kwargs: Any) -> Any:
        return _invoke_crystal_dialog_mixin(self, "molecule_editor.gui.crystal.packing_dialogs", "CrystalPackingDialogsMixin", "show_crystallographic_view_dialog", *args, **kwargs)
