from __future__ import annotations

from PySide6 import QtCore

from molecule_editor.config.constants import (
    BOND_ORDER_DISPLAY_MODES,
    CAMERA_PROJECTION_MODES,
    COLOR_MODES,
    DISPLAY_MODES,
    STYLE_MODES,
)
from molecule_editor.core.models import Molecule
from molecule_editor.settings import SettingScope, SettingsWriteTarget


class MainWindowVisualSettingsMixin:
    def _current_visual_scope(self, mol: Molecule | None = None) -> SettingScope:
        if mol is None:
            mol = getattr(self.view, "molecule", None)
        resolver = getattr(self, "settings_resolver", None)
        if resolver is None:
            return SettingScope.RUNTIME
        try:
            return resolver.section_scope(mol, "visual")
        except Exception:
            return SettingScope.RUNTIME

    def _visual_section_uses_structure_override(self, mol: Molecule | None = None) -> bool:
        return self._current_visual_scope(mol) is SettingScope.STRUCTURE

    def _notify_visual_runtime_ignored_for_structure_override(self) -> None:
        try:
            self.statusBar().showMessage("この構造は表示設定の個別設定が有効です。全体設定の変更は反映されません。", 5000)
        except Exception:
            pass

    def _sync_visual_tool_controls(self) -> None:
        sync = getattr(self, "_sync_visual_tool_area_controls", None)
        if callable(sync):
            try:
                sync()
            except Exception:
                pass

    def _apply_visual_setting_to_view(self, key: str, value: object) -> None:
        if key == "visual.display_mode":
            mode = str(value)
            if mode not in DISPLAY_MODES:
                return
            self._sync_combo_to_value("display_combo", mode)
            self._sync_action_group_to_value("model_group", mode)
            if self.view.display_mode != mode:
                self.view.set_display_mode(mode)
        elif key == "visual.color_mode":
            mode = str(value)
            if mode not in COLOR_MODES:
                return
            self._sync_action_group_to_value("color_group", mode)
            if self.view.color_mode != mode:
                self.view.set_color_mode(mode)
        elif key == "visual.style_mode":
            mode = str(value)
            if mode not in STYLE_MODES:
                return
            self._sync_combo_to_value("style_combo", mode)
            self._sync_action_group_to_value("style_group", mode)
            if self.view.style_mode != mode:
                self.view.set_style_mode(mode)
        elif key == "visual.bond_order_display_mode":
            mode = str(value)
            if mode not in BOND_ORDER_DISPLAY_MODES:
                return
            self._sync_combo_to_value("bond_order_display_combo", mode)
            self._sync_action_group_to_value("bond_order_display_group", mode)
            if self.view.bond_order_display_mode != mode:
                self.view.set_bond_order_display_mode(mode)
        elif key == "visual.atom_label_mode":
            mode = str(value)
            self._sync_combo_to_value("label_combo", mode)
            self._sync_action_group_to_value("label_group", mode)
            if getattr(self.view, "atom_label_mode", None) != mode:
                self.view.set_atom_label_mode(mode)
            mol = self.view.molecule
            if mol is not None and mode != "none" and len(mol.atoms) > 1000:
                self.statusBar().showMessage("原子数が多いためラベル表示を省略しました", 5000)
        elif key == "visual.outline_emphasis_enabled":
            enabled = bool(value)
            action = getattr(self, "outline_emphasis_action", None)
            if action is not None and action.isChecked() != enabled:
                blocker = QtCore.QSignalBlocker(action)
                try:
                    action.setChecked(enabled)
                finally:
                    del blocker
            if self.view.outline_emphasis_enabled != enabled:
                self.view.set_outline_emphasis_enabled(enabled)

    def _apply_visual_settings_for_molecule(self, mol: Molecule | None) -> None:
        resolver = getattr(self, "settings_resolver", None)
        if resolver is None:
            return
        try:
            values = resolver.resolve_section("visual", mol)
        except Exception:
            return
        for key in getattr(self.settings_registry, "keys_for_section", lambda _s: values.keys())("visual"):
            if key in values:
                self._apply_visual_setting_to_view(key, values[key])
        self._sync_visual_tool_controls()

    def _set_visual_runtime_setting(self, key: str, value: object) -> None:
        writer = getattr(self, "settings_writer", None)
        if writer is not None:
            try:
                value = writer.write(key, value, target=SettingsWriteTarget.RUNTIME)
            except Exception:
                pass
        mol = getattr(self.view, "molecule", None)
        if self._visual_section_uses_structure_override(mol):
            self._notify_visual_runtime_ignored_for_structure_override()
            # Keep toolbar/menu state aligned with the actually displayed structure-specific value.
            self._apply_visual_settings_for_molecule(mol)
            return
        self._apply_visual_setting_to_view(key, value)
        self._sync_visual_tool_controls()

    def _set_display_mode(self, mode: str) -> None:
        if mode not in DISPLAY_MODES:
            return
        self._set_visual_runtime_setting("visual.display_mode", mode)

    def _set_color_mode(self, mode: str) -> None:
        if mode not in COLOR_MODES:
            return
        self._set_visual_runtime_setting("visual.color_mode", mode)

    def _set_style_mode(self, mode: str) -> None:
        if mode not in STYLE_MODES:
            return
        self._set_visual_runtime_setting("visual.style_mode", mode)

    def _set_outline_emphasis_enabled(self, enabled: bool) -> None:
        self._set_visual_runtime_setting("visual.outline_emphasis_enabled", bool(enabled))

    def _set_bond_order_display_mode(self, mode: str) -> None:
        if mode not in BOND_ORDER_DISPLAY_MODES:
            return
        self._set_visual_runtime_setting("visual.bond_order_display_mode", mode)

    def _set_camera_projection_mode(self, mode: str) -> None:
        if mode not in CAMERA_PROJECTION_MODES:
            return
        self._sync_combo_to_value("camera_projection_combo", mode)
        self._sync_action_group_to_value("camera_projection_group", mode)
        current = self.view.molecule
        if hasattr(self, "_store_camera_projection_for_molecule"):
            self._store_camera_projection_for_molecule(current, mode)
        if self.view.camera_projection_mode != mode:
            self.view.set_camera_projection_mode(mode)

    def _sync_camera_projection_controls(self) -> None:
        self._sync_combo_to_value("camera_projection_combo", self.view.camera_projection_mode)
        self._sync_action_group_to_value("camera_projection_group", self.view.camera_projection_mode)

    def _set_atom_label_mode(self, mode: str) -> None:
        self._set_visual_runtime_setting("visual.atom_label_mode", mode)

