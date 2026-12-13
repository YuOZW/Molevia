from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.config.constants import (
    ATOM_LABEL_MODE_LABELS,
    BOND_ORDER_DISPLAY_MODE_LABELS,
    BOND_ORDER_DISPLAY_MODES,
    CAMERA_PROJECTION_LABELS,
    CAMERA_PROJECTION_MODES,
    COLOR_MODE_LABELS,
    CRYSTAL_VIEW_LABELS,
    COLOR_MODES,
    DEFAULT_ELEMENT_CONFIG_PATH,
    DISPLAY_MODE_LABELS,
    DISPLAY_MODES,
    EXPORT_IMAGE_SCALE_DEFAULT,
    EXPORT_IMAGE_SCALE_MAX,
    SAVE_STRUCTURE_FILTER,
    STYLE_MODE_LABELS,
    STYLE_MODES,
    VIEW_CAMERA_POLICY_LABELS,
    VIEW_CAMERA_POLICY_MODES,
    SUPPORTED_STRUCTURE_FILTER,
)
from molecule_editor.gui.file_dialogs import get_open_file_name
from molecule_editor.core.documents import (
    DocumentCapabilities,
    DocumentEditError,
    DocumentKind,
    annotate_document_kind,
    capabilities_for_molecule,
    document_kind_for_molecule,
    document_label,
    is_crystal_document,
    require_geometry_editable,
)
from molecule_editor.core.document_io import documents_to_molecules, read_structure_documents
from molecule_editor.core.coordinate_text import molecule_to_coordinate_text
from molecule_editor.core.molecule_io import (
    molecule_summary_text,
    molecule_to_xyz_text,
    save_structure_file,
    update_molecule_from_xyz_text,
)
from molecule_editor.core.models import Atom, Bond, Molecule, bond_effective_valence_order, normalize_bond_order
from molecule_editor.core.performance import perf_span
from molecule_editor.gui.app_icon import apply_app_icon
from molecule_editor.gui.main_window_side_text import MainWindowSideTextMixin
from molecule_editor.gui.vtk_prewarm_preferences import apply_vtk_prewarm_preference, shutdown_vtk_prewarm
from molecule_editor.gui.lazy_numeric_helpers import angle_deg, dihedral_deg, distance
from molecule_editor.settings import PersistentSettingsProfile, SettingsWriteTarget
from molecule_editor.gui.main_window_constants import (
    FREQUENCY_ROLE,
    GAUSSIAN_FREQUENCY_TREE_KINDS,
    GAUSSIAN_JOB_TYPE_LABELS,
    PERIODIC_TABLE_POSITIONS,
    SUMMARY_ROLE,
    TD_STATE_ROLE,
    TREE_KIND_ROLE,
    TREE_SUMMARY_LAZY_ROLE,
    TREE_TITLE_ROLE,
    Snapshot,
)


def _image_clipboard_mime_data(image: QtGui.QImage) -> QtCore.QMimeData:
    buffer = QtCore.QBuffer()
    if not buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly) or not image.save(buffer, "PNG"):
        raise RuntimeError("PNG形式のクリップボード画像を作成できませんでした。")
    mime_data = QtCore.QMimeData()
    mime_data.setImageData(image)
    mime_data.setData("image/png", buffer.data())
    return mime_data


class MainWindowViewStateMixin(MainWindowSideTextMixin):
    def _side_text_molecule_to_xyz_text(self, mol):  # noqa: ANN001, ANN201
        """Return XYZ text through the legacy view-state module global.

        Tests and downstream plugins have historically monkeypatched
        ``molecule_editor.gui.main_window_view_state.molecule_to_xyz_text``.
        Keep that monkeypatch point effective even though side text rendering
        moved to ``main_window_side_text`` in alpha 1.1.112.
        """
        return molecule_to_xyz_text(mol)
    def _side_text_molecule_to_coordinate_text(self, mol, fmt="xyz"):  # noqa: ANN001, ANN201
        """Return coordinate text in the requested display format."""
        return molecule_to_coordinate_text(mol, fmt)
    def _side_text_molecule_summary_text(self, mol):  # noqa: ANN001, ANN201
        """Return molecule summary through the legacy view-state module global."""
        return molecule_summary_text(mol)
    def _sync_combo_to_value(self, combo_name: str, value: str) -> None:
        combo = getattr(self, combo_name, None)
        if combo is None:
            return
        idx = combo.findData(value)
        if idx >= 0 and combo.currentIndex() != idx:
            blocker = QtCore.QSignalBlocker(combo)
            try:
                combo.setCurrentIndex(idx)
            finally:
                del blocker
    def _sync_action_group_to_value(self, group_name: str, value: str) -> None:
        group = getattr(self, group_name, None)
        if group is None:
            return
        for action in group.actions():
            if action.data() == value and not action.isChecked():
                blocker = QtCore.QSignalBlocker(group)
                try:
                    action.setChecked(True)
                finally:
                    del blocker
                break
    def _selection_atoms(self) -> List[Atom]:
        mol = self.view.molecule
        if mol is None:
            return []
        atoms: List[Atom] = []
        for idx in self.view.selected_atoms:
            if 0 <= int(idx) < len(mol.atoms):
                atoms.append(mol.atoms[int(idx)])
        return atoms

    def _on_view_selection_changed(self) -> None:
        selection_count = len(getattr(self.view, "selected_atoms", []) or [])
        reason = str(getattr(self.view, "_selection_changed_reason", "") or "selection")
        with perf_span("gui.selection.main_window.on_view_selection_changed", selection_count=selection_count, reason=reason):
            if reason == "molecule_switch_empty_selection" and selection_count == 0:
                # Display switching performs action/crystal/workflow sync after
                # view.set_molecule() returns.  Avoid doing the same work inside
                # the empty selection signal emitted as part of molecule switch.
                return
            atoms = self._selection_atoms()
            n = len(atoms)
            if n >= 2:
                ensure_measurement = getattr(self, "_ensure_measurement_panel", None)
                if callable(ensure_measurement):
                    ensure_measurement()
            with perf_span("gui.selection.main_window.status_message", selection_count=n, reason=reason):
                if n == 1:
                    a = atoms[0]
                    idx = self.view.selected_atoms[0] + 1 if self.view.selected_atoms else 0
                    self.statusBar().showMessage(
                        f"原子 {idx} {a.symbol}: x={a.x:.6f}, y={a.y:.6f}, z={a.z:.6f}"
                    )
                elif n == 2:
                    idxs = [i + 1 for i in self.view.selected_atoms[:2]]
                    self.statusBar().showMessage(
                        f"原子 {idxs[0]}-{idxs[1]} 間距離: {distance(atoms[0], atoms[1]):.6f} Å"
                    )
                elif n == 3:
                    idxs = [i + 1 for i in self.view.selected_atoms[:3]]
                    self.statusBar().showMessage(
                        f"原子 {idxs[0]}-{idxs[1]}-{idxs[2]} の角度: {angle_deg(atoms[0], atoms[1], atoms[2]):.4f}°"
                    )
                elif n == 4:
                    idxs = [i + 1 for i in self.view.selected_atoms[:4]]
                    self.statusBar().showMessage(
                        f"原子 {idxs[0]}-{idxs[1]}-{idxs[2]}-{idxs[3]} の二面角: {dihedral_deg(atoms[0], atoms[1], atoms[2], atoms[3]):.4f}°"
                    )
                elif n > 4:
                    self.statusBar().showMessage(f"{n} 原子を選択中")
                else:
                    # Do not clear unrelated transient messages such as file-open or save
                    # notifications aggressively.  A short message is still useful when
                    # the user explicitly clears selection.
                    self.statusBar().showMessage("原子は選択されていません", 2000)
            with perf_span("gui.selection.main_window.update_actions_enabled"):
                self._update_actions_enabled()
            with perf_span("gui.selection.main_window.sync_crystal_actions"):
                self._sync_crystal_actions(self.view.molecule)

    def copy_image_to_clipboard(self, transparent: bool = False) -> None:
        if self.view.molecule is None:
            return
        try:
            qimage = self.view.capture_qimage(transparent=bool(transparent), scale=1)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "画像コピーエラー", str(exc))
            return
        # Include an explicit PNG representation as well as Qt's generic image
        # payload. Some Windows consumers (notably Office) select a legacy DIB
        # clipboard format that drops or misreads alpha.
        try:
            mime_data = _image_clipboard_mime_data(qimage)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "画像コピーエラー", str(exc))
            return
        QtWidgets.QApplication.clipboard().setMimeData(mime_data)
        label = "透明背景画像" if transparent else "画像"
        self.statusBar().showMessage(f"{label}をクリップボードにコピーしました", 3000)

    def _refresh_side_texts(self, update_coordinate: bool = True, *, force_immediate: bool = False) -> None:
        self._ensure_side_text_refresh_state()
        mol = self.view.molecule
        atom_count = len(getattr(mol, "atoms", []) or []) if mol is not None else 0
        with perf_span(
            "gui.main_window.refresh_side_texts",
            update_coordinate=update_coordinate,
            atom_count=atom_count,
            force_immediate=bool(force_immediate),
        ):
            if not force_immediate and self._should_defer_side_text_refresh_for_current_input():
                self._mark_side_texts_dirty(
                    coordinate=bool(update_coordinate),
                    summary=True,
                    calculation=True,
                )
                self._schedule_deferred_side_text_refresh(
                    update_coordinate=bool(update_coordinate),
                    reason="refresh_side_texts_during_input",
                )
                with perf_span("gui.main_window.refresh_side_texts.deferred_for_input"):
                    pass
                with perf_span("gui.main_window.refresh_side_texts.apply_workspace"):
                    self._apply_workspace_for_current_molecule()
                with perf_span("gui.main_window.refresh_side_texts.update_actions_enabled"):
                    self._update_actions_enabled()
                return
            if update_coordinate:
                self.refresh_coordinate_text_if_visible(mark_dirty=True)
            with perf_span("gui.main_window.refresh_side_texts.summary_text"):
                self.refresh_summary_text_if_visible(mark_dirty=True)
            with perf_span("gui.main_window.refresh_side_texts.calculation_text"):
                self.refresh_calculation_text_if_visible(mark_dirty=True)
            with perf_span("gui.main_window.refresh_side_texts.apply_workspace"):
                self._apply_workspace_for_current_molecule()
            with perf_span("gui.main_window.refresh_side_texts.update_actions_enabled"):
                self._update_actions_enabled()

    def _save_preferences_values(
        self,
        persistent_values: dict[str, object],
        *,
        rotation_sensitivity: float | None = None,
        default_visual_preset: str | None = None,
        high_quality_image_scale: int | None = None,
        builder_template_path: str | None = None,
        vtk_prewarm_policy: str | None = None,
    ) -> dict[str, object]:
        """Compatibility entry point for pre-category Preferences integrations.

        New Preferences UI submits a complete ``MoleviaPreferences`` object.
        This helper remains for old plugins/tests and mutates the canonical
        preference model rather than the deprecated flat AppSettings store.
        """
        from dataclasses import replace

        writer = getattr(self, "settings_writer", None)
        if writer is None:
            raise RuntimeError("settings writer is not initialized")
        updated: dict[str, object] = {}
        for key, value in persistent_values.items():
            if writer.persistent.has_persistent_storage(key):
                updated[key] = writer.write(key, value, target=SettingsWriteTarget.PERSISTENT)

        prefs = writer.preferences
        visual = prefs.visual
        output = prefs.visual_output
        builder = prefs.builder
        general = prefs.general
        if rotation_sensitivity is not None:
            visual = replace(visual, rotation_sensitivity=rotation_sensitivity)
        if default_visual_preset is not None:
            visual = replace(visual, visual_preset=default_visual_preset)
        if high_quality_image_scale is not None:
            output = replace(output, image_scale=high_quality_image_scale)
        if builder_template_path is not None:
            builder = replace(builder, template_path=str(builder_template_path or "").strip())
        if vtk_prewarm_policy is not None:
            general = replace(general, vtk_prewarm_policy=str(vtk_prewarm_policy))
        prefs = replace(prefs, visual=visual, visual_output=output, builder=builder, general=general).normalized()
        self._apply_molevia_preferences(prefs)
        return updated

    def _load_molevia_preferences(self):
        return self.preferences

    def _apply_molevia_preferences(self, preferences) -> None:
        from molecule_editor.config.preferences_store import app_settings_from_preferences, save_preferences_with_legacy_mirror
        from molecule_editor.settings.structure_profile import StructureSettingsProfile
        from molecule_editor.settings.scopes import SettingScope

        preferences = preferences.normalized()
        element_candidate = None
        if preferences.builder.element_config_path:
            from molecule_editor.config.elements import ElementStyleConfig
            element_candidate = ElementStyleConfig.from_file(preferences.builder.element_config_path)
        save_preferences_with_legacy_mirror(preferences)
        self.preferences = preferences
        self.app_settings = app_settings_from_preferences(preferences)
        persistent = getattr(self, "persistent_settings_profile", None)
        if persistent is not None:
            persistent.replace_preferences(preferences)
        if element_candidate is not None:
            from molecule_editor.config import elements as element_config
            element_config.ELEMENT_CONFIG = element_candidate

        runtime_values = {
            "visual.display_mode": preferences.visual.display_mode,
            "visual.color_mode": preferences.visual.color_mode,
            "visual.style_mode": preferences.visual.style_mode,
            "visual.bond_order_display_mode": preferences.visual.bond_order_display_mode,
            "visual.auto_bond_order_inference": preferences.visual.auto_bond_order_inference,
            "visual.atom_label_mode": preferences.visual.atom_label_mode,
            "visual.outline_emphasis_enabled": preferences.visual.outline_emphasis_enabled,
            "camera.projection_mode": preferences.visual.camera_projection_mode,
            "camera.view_policy": preferences.visual.view_camera_policy,
            "crystal.display_mode": preferences.crystal_display.default_packing_mode,
            "crystal_overlay.cell_visible": preferences.crystal_display.show_cell_frame,
            "crystal_overlay.ellipsoid_probability": preferences.crystal_display.adp_probability,
            "crystal_overlay.ellipsoid_style": preferences.crystal_display.adp_style,
            "analysis.xrd_wavelength": preferences.crystal_display.xrd_wavelength,
            "analysis.void_probe_radius": preferences.crystal_display.void_probe_radius,
        }
        for key, value in runtime_values.items():
            try:
                self.runtime_settings.set(key, value)
            except Exception:
                pass

        loader = getattr(self, "_file_loader", None)
        if loader is not None:
            loader.auto_bond_order_inference = preferences.visual.auto_bond_order_inference
            if hasattr(loader, "load_preferences"):
                loader.load_preferences = preferences.file_loading
            if hasattr(loader, "crystal_display_preferences"):
                loader.crystal_display_preferences = preferences.crystal_display

        view = getattr(self, "view", None)
        current_molecule = getattr(view, "molecule", None) if view is not None else None
        visual_overridden = False
        if current_molecule is not None:
            try:
                visual_overridden = StructureSettingsProfile(current_molecule, self.settings_registry).get_section_scope("visual") is SettingScope.STRUCTURE
            except Exception:
                visual_overridden = False
        if view is not None:
            view.set_rotation_sensitivity(preferences.visual.rotation_sensitivity)
            if hasattr(view, "set_rotation_mouse_button"):
                view.set_rotation_mouse_button(preferences.visual.rotation_mouse_button)
            if hasattr(view, "set_wheel_zoom_factor"):
                view.set_wheel_zoom_factor(preferences.visual.wheel_zoom_factor)
            if not visual_overridden:
                apply_visual = getattr(self, "_apply_visual_settings_for_molecule", None)
                if callable(apply_visual):
                    apply_visual(current_molecule)
                else:
                    try:
                        view.atom_label_mode = preferences.visual.atom_label_mode
                    except Exception:
                        pass
        apply_vtk_prewarm_preference(self, preferences.general.vtk_prewarm_policy)
        self._apply_shortcut_preferences(preferences.shortcuts.overrides)

        combo = getattr(self, "view_camera_policy_combo", None)
        if combo is not None:
            idx = combo.findData(preferences.visual.view_camera_policy)
            if idx >= 0:
                combo.setCurrentIndex(idx)

        if not preferences.general.remember_window_layout:
            try:
                from molecule_editor.config.ui_state import clear_window_layout_state
                clear_window_layout_state()
            except Exception:
                pass
        if not preferences.general.remember_workspace_mode:
            try:
                from molecule_editor.config.ui_state import clear_workspace_state
                clear_workspace_state()
            except Exception:
                pass

    def _apply_shortcut_preferences(self, overrides: dict[str, str] | None = None) -> None:
        from molecule_editor.core.shortcut_registry import effective_shortcuts

        mapping = {
            "file.open": "open_action", "file.save": "save_action", "file.save_as": "save_as_action",
            "edit.select_all": "select_all_action", "edit.delete": "delete_atoms_action",
            "edit.change_bond": "change_bond_action", "edit.change_angle": "change_angle_action",
            "edit.change_dihedral": "change_dihedral_action", "view.center": "center_view_action",
            "tools.builder": "structure_builder_action", "tools.calculation_setup": "calculation_setup_action",
            "help.manual": "show_manual_action",
        }
        effective = effective_shortcuts(overrides)
        for action_id, attribute in mapping.items():
            action = getattr(self, attribute, None)
            if action is not None:
                action.setShortcut(effective.get(action_id, ""))

    def _restore_persistent_ui_state(self) -> bool:
        try:
            from molecule_editor.gui.window_ui_state import restore_window_ui_state
            return bool(restore_window_ui_state(self, getattr(self, "preferences", None)))
        except Exception:
            self._ui_state_geometry_restored = False
            return False

    def _save_persistent_ui_state(self) -> None:
        try:
            from molecule_editor.gui.window_ui_state import capture_window_ui_state
            capture_window_ui_state(self, getattr(self, "preferences", None))
        except Exception:
            pass

    def show_preferences(self) -> None:
        from molecule_editor.gui.preferences import PreferencesDialog

        dialog = PreferencesDialog(self.preferences, self, apply_callback=self._apply_molevia_preferences)
        dialog.exec()

    def show_about(self) -> None:
        """Open the dedicated About dialog introduced in beta 1.2.73."""
        from molecule_editor.gui.about_dialog import AboutMoleviaDialog

        dialog = AboutMoleviaDialog(
            self,
            open_help_topic=lambda topic_id: self._help_controller_instance().show_topic(topic_id),
        )
        dialog.exec()

    def _on_molecule_modified(self) -> None:
        mol = self.view.molecule
        self._mark_side_texts_dirty(coordinate=True, summary=True, calculation=True)
        if mol is not None:
            self.view.normalize_selection(emit=False)
            self._update_tree_for_molecule(mol)
        coordinate_editor = getattr(self, "coordinate_editor", None)
        self._refresh_side_texts(
            update_coordinate=not bool(coordinate_editor is not None and coordinate_editor.hasFocus())
        )

    def _shutdown_vtk_resources(self) -> None:
        if self._is_closing:
            return
        self._is_closing = True

        shutdown_vtk_prewarm(self)

        self._file_loader.shutdown()

        for timer_name in (
            "_coordinate_apply_timer",
            "_animation_timer",
            "_vibration_timer",
        ):
            timer = getattr(self, timer_name, None)
            try:
                if timer is not None:
                    timer.stop()
            except Exception:
                pass

        try:
            self._stop_gaussian_animation()
        except Exception:
            pass
        try:
            self._stop_vibration_animation()
        except Exception:
            pass

        for dialog in list(getattr(self, "_energy_plot_dialogs", [])):
            try:
                dialog.close()
            except Exception:
                pass
        self._energy_plot_dialogs.clear()

        for dialog in list(getattr(self, "_orbital_analysis_dialogs", [])):
            try:
                dialog.close()
            except Exception:
                pass
        self._orbital_analysis_dialogs.clear()

        builder = getattr(self, "_structure_builder_dialog", None)
        if builder is not None:
            try:
                builder.close()
            except Exception:
                try:
                    builder.preview_view.shutdown_vtk()
                except Exception:
                    pass
            self._structure_builder_dialog = None

        try:
            self.view.shutdown_vtk()
        except Exception:
            pass

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        if self._file_loading_active or self._file_loader.is_running():
            # The synchronous path also processes close events between files.
            # Finish the current batch before tearing down the viewport.
            event.ignore()
            self._close_after_file_load = True
            self.cancel_file_loading()
            return
        self._save_persistent_ui_state()
        comparison = getattr(self, "_crystal_comparison_window", None)
        if comparison is not None:
            comparison.close()
        self._shutdown_vtk_resources()
        super().closeEvent(event)

    def _set_edit_mode(self, checked: bool) -> None:
        checked = bool(checked)
        if checked and not self._document_capabilities().geometry_editable:
            checked = False
        if self._edit_mode_enabled == checked and self.edit_mode_action.isChecked() == checked:
            return
        self._edit_mode_enabled = checked
        if checked and self._build_mode_enabled:
            self._build_mode_enabled = False
            self.build_mode_action.blockSignals(True)
            self.build_mode_action.setChecked(False)
            self.build_mode_action.blockSignals(False)
        if checked and self._structure_builder_dialog is not None and self._structure_builder_dialog.isVisible():
            self._close_structure_builder_dialog(sync_modes_on_close=False)
        if self.edit_mode_action.isChecked() != checked:
            self.edit_mode_action.blockSignals(True)
            self.edit_mode_action.setChecked(checked)
            self.edit_mode_action.blockSignals(False)
        self._update_actions_enabled()
        self.statusBar().showMessage("編集モード ON" if checked else "編集モード OFF", 2500)

    def _set_build_mode(self, checked: bool) -> None:
        checked = bool(checked)
        if checked and not self._document_capabilities().build_tools_enabled:
            checked = False
        if self._build_mode_enabled == checked and self.build_mode_action.isChecked() == checked:
            return
        self._build_mode_enabled = checked
        if checked and self._edit_mode_enabled:
            self._edit_mode_enabled = False
            self.edit_mode_action.blockSignals(True)
            self.edit_mode_action.setChecked(False)
            self.edit_mode_action.blockSignals(False)
        if self.build_mode_action.isChecked() != checked:
            self.build_mode_action.blockSignals(True)
            self.build_mode_action.setChecked(checked)
            self.build_mode_action.blockSignals(False)
        if checked:
            self.view.clear_selection()
            if hasattr(self, "set_builder_mode"):
                self.set_builder_mode("select", announce=False, force=True)
        else:
            self._structure_builder_active_tool = None
            if hasattr(self, "set_builder_mode"):
                self.set_builder_mode("select", announce=False, force=True)
            self._sync_builder_tool_actions()
            self._close_structure_builder_dialog(sync_modes_on_close=True)
        self._update_actions_enabled()
        self.statusBar().showMessage("構築モード ON" if checked else "構築モード OFF", 2500)
        if checked:
            self.show_structure_builder()

    def _require_edit_mode(self) -> bool:
        if self._edit_mode_enabled:
            return True
        QtWidgets.QMessageBox.information(self, "編集モード", "編集モードをONにしてください。")
        return False

    def _require_build_mode(self) -> bool:
        if self._build_mode_enabled:
            return True
        QtWidgets.QMessageBox.information(self, "構築モード", "構築モードをONにしてください。")
        return False

    def _visualization_tool_active(self) -> bool:
        active_dialogs: List[OrbitalAnalysisDialog] = []
        active = False
        for dialog in list(self._orbital_analysis_dialogs):
            try:
                visible = bool(dialog.isVisible())
            except RuntimeError:
                continue
            if visible:
                active = True
                active_dialogs.append(dialog)
        if len(active_dialogs) != len(self._orbital_analysis_dialogs):
            self._orbital_analysis_dialogs = active_dialogs
        return active

    def _update_visualization_tool_restriction(self) -> None:
        restricted = self._visualization_tool_active()
        if restricted:
            if self._edit_mode_enabled:
                self._edit_mode_enabled = False
                blocker = QtCore.QSignalBlocker(self.edit_mode_action)
                try:
                    self.edit_mode_action.setChecked(False)
                finally:
                    del blocker
            if self._build_mode_enabled:
                self._build_mode_enabled = False
                blocker = QtCore.QSignalBlocker(self.build_mode_action)
                try:
                    self.build_mode_action.setChecked(False)
                finally:
                    del blocker
            if hasattr(self, "set_builder_mode"):
                self.set_builder_mode("select", announce=False, force=True)
            if self._structure_builder_dialog is not None and self._structure_builder_dialog.isVisible():
                self._close_structure_builder_dialog(sync_modes_on_close=False)
        self.tree.setEnabled(not restricted)
        self.tool_scroll.setEnabled(not restricted)
        self.view.selection_interaction_enabled = not restricted
        self._update_actions_enabled()

    def _update_actions_enabled(self) -> None:
        mol = self.view.molecule
        caps = self._document_capabilities(mol)
        has_mol = caps.has_molecule

        # First restore the normal enable state for every action that can be
        # disabled by temporary tool restrictions.  The previous implementation
        # disabled these actions while an orbital analysis window was open but
        # did not re-enable all of them after the dialog was closed.
        self.new_action.setEnabled(True)
        self.open_action.setEnabled(not getattr(self, "_file_loading_active", False))
        self.quit_action.setEnabled(True)
        self.load_element_config_action.setEnabled(True)
        self.axes_action.setEnabled(True)
        self.outline_emphasis_action.setEnabled(True)
        self.edit_mode_action.setEnabled(caps.geometry_editable)
        self.build_mode_action.setEnabled(caps.build_tools_enabled)

        self.save_action.setEnabled(caps.can_save_in_place or bool(mol and mol.metadata.get("crystal_scene_path")))
        self.save_as_action.setEnabled(caps.can_save_as)
        self.save_crystal_scene_action.setEnabled(self._can_save_crystal_scene(mol))
        self.save_image_action.setEnabled(has_mol)
        self.copy_image_action.setEnabled(has_mol)
        self.copy_transparent_image_action.setEnabled(has_mol)
        self.export_rotation_frames_action.setEnabled(has_mol)
        self.export_report_action.setEnabled(has_mol)
        self.export_atoms_csv_action.setEnabled(has_mol)
        self.export_bonds_csv_action.setEnabled(has_mol)
        self.export_measurements_csv_action.setEnabled(has_mol and bool(getattr(self.view, "selected_atoms", [])))
        self.export_crystal_interactions_csv_action.setEnabled(caps.crystal_tools_enabled)
        self.export_publication_crystal_figure_action.setEnabled(caps.crystal_tools_enabled)
        self.export_overlay_rmsd_csv_action.setEnabled(caps.overlay_tools_enabled)
        self.clear_open_files_action.setEnabled(bool(self.molecules) and not getattr(self, "_file_loading_active", False))
        self.undo_action.setEnabled(bool(mol and (mol.metadata.get("_crystal_figure_undo") or (caps.geometry_editable and self._undo.get(id(mol), [])))))
        self.redo_action.setEnabled(bool(mol and (mol.metadata.get("_crystal_figure_redo") or (caps.geometry_editable and self._redo.get(id(mol), [])))))

        # Selection/navigation actions remain available whenever a molecule is
        # displayed.  Geometry-changing actions are gated by document kind and
        # mode buttons.
        self._set_actions_enabled(
            (
                self.clear_selection_action,
                self.select_all_action,
                self.invert_selection_action,
                self.center_view_action,
            ),
            has_mol,
        )
        self.select_component_action.setEnabled(has_mol and bool(getattr(self.view, "selected_atoms", [])))
        self._set_actions_enabled(
            (
                self.mo_analysis_action,
                self.surface_map_action,
                self.calculation_setup_action,
                self.structure_builder_action,
                self.quick_clean_action,
                self.quick_clean_settings_action,
                self.add_missing_hydrogens_action,
                self.relayout_hydrogens_action,
                self.generate_3d_action,
                self.conformer_search_action,
            ),
            False,
        )
        self.mo_analysis_action.setEnabled(caps.orbital_analysis_enabled)
        self.surface_map_action.setEnabled(has_mol)
        self.calculation_setup_action.setEnabled(caps.calculation_setup_enabled)
        self.structure_builder_action.setEnabled(caps.build_tools_enabled)
        self._set_builder_tool_actions_enabled(caps.build_tools_enabled)
        self.quick_clean_action.setEnabled(caps.quick_clean_enabled)
        self.quick_clean_settings_action.setEnabled(caps.quick_clean_enabled)

        edit_enabled = caps.geometry_editable and self._edit_mode_enabled
        build_enabled = caps.build_tools_enabled and self._build_mode_enabled

        self._set_actions_enabled(
            (
                self.change_bond_action,
                self.infer_bond_orders_action,
                self.change_distance_action,
                self.change_angle_action,
                self.change_dihedral_action,
                self.translate_selected_action,
                self.rotate_selected_action,
                self.rotate_bond_axis_action,
                self.add_missing_hydrogens_action,
                self.relayout_hydrogens_action,
                self.generate_3d_action,
                self.conformer_search_action,
            ),
            edit_enabled,
        )

        self.delete_atoms_action.setEnabled(build_enabled)

        self._set_action_groups_enabled(
            (
                self.model_group,
                self.color_group,
                self.style_group,
                self.bond_order_display_group,
                self.camera_projection_group,
                self.label_group,
            ),
            True,
        )
        for combo in (self.display_combo, self.style_combo, self.bond_order_display_combo, self.camera_projection_combo, self.label_combo):
            combo.setEnabled(True)

        self._sync_overlay_actions(mol)
        self._sync_crystal_actions(mol)
        panel = getattr(self, "structure_edit_panel", None)
        if panel is not None:
            try:
                panel.refresh()
            except Exception:
                pass

        if self._visualization_tool_active():
            # While the MO analysis/density preview window is open, keep the VTK
            # view interactive for rotation and allow image export plus visual
            # style changes only.  Disable file/edit/build/analysis operations
            # to avoid changing the molecular data underneath the active cube view.
            blocked_actions = (
                self.new_action,
                self.open_action,
                self.save_action,
                self.save_as_action,
                self.clear_open_files_action,
                self.undo_action,
                self.redo_action,
                self.clear_selection_action,
                self.select_all_action,
                self.invert_selection_action,
                self.delete_atoms_action,
                self.change_bond_action,
                self.infer_bond_orders_action,
                self.change_distance_action,
                self.change_angle_action,
                self.change_dihedral_action,
                self.select_component_action,
                self.translate_selected_action,
                self.rotate_selected_action,
                self.rotate_bond_axis_action,
                self.edit_mode_action,
                self.build_mode_action,
                self.mo_analysis_action,
                self.surface_map_action,
                self.calculation_setup_action,
                self.structure_builder_action, self.builder_delete_atom_action, self.builder_valence_up_action, self.builder_valence_down_action,
                self.quick_clean_action,
                self.quick_clean_settings_action,
                self.add_missing_hydrogens_action,
                self.relayout_hydrogens_action,
                self.generate_3d_action,
                self.conformer_search_action,
                self.load_element_config_action,
                self.center_view_action,
            )
            self._set_actions_enabled(blocked_actions, False)
            self.save_image_action.setEnabled(has_mol)
            self.copy_image_action.setEnabled(has_mol)
            self.copy_transparent_image_action.setEnabled(has_mol)
            self.export_rotation_frames_action.setEnabled(has_mol)
            self.export_report_action.setEnabled(has_mol)
            self.export_atoms_csv_action.setEnabled(has_mol)
            self.export_bonds_csv_action.setEnabled(has_mol)
            self.export_measurements_csv_action.setEnabled(has_mol and bool(getattr(self.view, "selected_atoms", [])))
            self.export_crystal_interactions_csv_action.setEnabled(caps.crystal_tools_enabled)
            self.export_publication_crystal_figure_action.setEnabled(caps.crystal_tools_enabled)
            self.export_overlay_rmsd_csv_action.setEnabled(caps.overlay_tools_enabled)
            self.axes_action.setEnabled(True)
            self.outline_emphasis_action.setEnabled(True)
