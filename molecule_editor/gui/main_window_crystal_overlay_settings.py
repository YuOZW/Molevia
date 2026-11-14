from __future__ import annotations

from typing import Any

from PySide6 import QtCore

from molecule_editor.core.models import Molecule
from molecule_editor.settings import SettingScope, SettingsWriteTarget
from molecule_editor.settings.dirty import invalidation_categories_for_settings, mark_molecule_dirty


_LAYER_TO_SETTING = {
    "hbond": "crystal_overlay.hbond_visible",
    "short_contact": "crystal_overlay.short_contact_visible",
    "halogen": "crystal_overlay.halogen_visible",
    "pi": "crystal_overlay.pi_visible",
    "ch_pi": "crystal_overlay.ch_pi_visible",
}
_SETTING_TO_LAYER = {value: key for key, value in _LAYER_TO_SETTING.items()}

_ACTION_SETTING_PAIRS = (
    ("crystal_cell_frame_action", "crystal_overlay.cell_visible"),
    ("crystal_hbond_action", "crystal_overlay.hbond_visible"),
    ("crystal_short_contact_action", "crystal_overlay.short_contact_visible"),
    ("crystal_halogen_bond_action", "crystal_overlay.halogen_visible"),
    ("crystal_pi_action", "crystal_overlay.pi_visible"),
    ("crystal_ch_pi_action", "crystal_overlay.ch_pi_visible"),
    ("crystal_ellipsoid_action", "crystal_overlay.ellipsoid_visible"),
    ("crystal_miller_plane_action", "crystal_overlay.miller_plane_visible"),
    ("crystal_void_action", "crystal_overlay.void_visible"),
    ("crystal_polyhedra_action", "crystal_overlay.polyhedra_enabled"),
    ("crystal_morphology_action", "crystal_overlay.morphology_visible"),
)


class MainWindowCrystalOverlaySettingsMixin:
    """Scoped settings bridge for crystal overlay visibility parameters."""

    def _current_crystal_overlay_scope(self, mol: Molecule | None = None) -> SettingScope:
        if mol is None:
            mol = getattr(self.view, "molecule", None)
        resolver = getattr(self, "settings_resolver", None)
        if resolver is None:
            return SettingScope.RUNTIME
        try:
            return resolver.section_scope(mol, "crystal_overlay")
        except Exception:
            return SettingScope.RUNTIME

    def _crystal_overlay_section_uses_structure_override(self, mol: Molecule | None = None) -> bool:
        return self._current_crystal_overlay_scope(mol) is SettingScope.STRUCTURE

    def _crystal_overlay_tool_target(self, mol: Molecule | None = None) -> SettingsWriteTarget:
        return SettingsWriteTarget.STRUCTURE if self._crystal_overlay_section_uses_structure_override(mol) else SettingsWriteTarget.RUNTIME

    def _effective_crystal_overlay_settings(self, mol: Molecule | None) -> dict[str, Any]:
        resolver = getattr(self, "settings_resolver", None)
        if resolver is None or mol is None:
            return {}
        try:
            return resolver.resolve_section("crystal_overlay", mol)
        except Exception:
            return {}

    def _notify_crystal_overlay_runtime_ignored_for_structure_override(self) -> None:
        try:
            self.statusBar().showMessage("この構造は結晶オーバーレイの個別設定が有効です。全体設定の変更は反映されません。", 5000)
        except Exception:
            pass

    def _mark_crystal_overlay_runtime_dirty_for_non_active(self, active_mol: Molecule | None = None) -> None:
        registry = getattr(self, "settings_registry", None)
        if registry is None:
            return
        try:
            categories = invalidation_categories_for_settings(registry.keys_for_section("crystal_overlay"), registry)
        except Exception:
            categories = {"overlay"}
        for mol in list(getattr(self, "molecules", [])):
            if mol is active_mol:
                continue
            if not self._is_crystal_molecule(mol):
                continue
            if self._crystal_overlay_section_uses_structure_override(mol):
                continue
            try:
                mark_molecule_dirty(mol, categories)
            except Exception:
                pass

    def _write_crystal_overlay_setting(
        self,
        key: str,
        value: object,
        *,
        target: SettingsWriteTarget,
        molecule: Molecule | None = None,
    ) -> Any:
        writer = getattr(self, "settings_writer", None)
        if writer is None:
            return value
        return writer.write(key, value, target=target, molecule=molecule if target is SettingsWriteTarget.STRUCTURE else None)

    def _write_crystal_overlay_section(
        self,
        values: dict[str, Any],
        *,
        target: SettingsWriteTarget,
        molecule: Molecule | None = None,
    ) -> dict[str, Any]:
        writer = getattr(self, "settings_writer", None)
        if writer is None:
            return values
        return writer.write_section("crystal_overlay", values, target=target, molecule=molecule if target is SettingsWriteTarget.STRUCTURE else None)

    def _set_crystal_overlay_status(self, message: str, timeout: int = 4000) -> None:
        try:
            self.statusBar().showMessage(message, timeout)
        except Exception:
            pass

    def _apply_crystal_overlay_setting_to_view(self, key: str, value: object, mol: Molecule | None = None) -> None:
        mol = mol if mol is not None else getattr(self.view, "molecule", None)
        if mol is not None and not self._is_crystal_molecule(mol):
            return
        if key == "crystal_overlay.cell_visible":
            self.view.set_crystal_cell_visible(bool(value))
        elif key in _SETTING_TO_LAYER:
            self.view.set_crystal_interaction_layer(_SETTING_TO_LAYER[key], bool(value))
        elif key == "crystal_overlay.custom_contact_visible":
            contacts = list(getattr(self.view, "crystal_custom_contacts", []) or (getattr(mol, "metadata", {}) or {}).get("crystal_custom_contacts") or [])
            if bool(value) and not contacts:
                self.view.crystal_custom_contact_visible = False
                refresher = getattr(self.view, "_request_crystal_overlay_category_refresh", None)
                if callable(refresher):
                    refresher("interactions", source="custom_contact_empty")
                else:
                    self.view.refresh_crystal_overlay(render=True, source="custom_contact_empty")
                self._set_crystal_overlay_status("ユーザー定義contactの結果がないため、表示だけを有効化できません。", 3500)
            else:
                self.view.set_crystal_custom_contacts(contacts, visible=bool(value))
        elif key == "crystal_overlay.highlight_contact_visible":
            contacts = list(getattr(self.view, "crystal_highlight_contacts", []) or (getattr(mol, "metadata", {}) or {}).get("crystal_highlight_contacts") or [])
            if bool(value) and not contacts:
                self.view.crystal_highlight_contact_visible = False
                refresher = getattr(self.view, "_request_crystal_overlay_category_refresh", None)
                if callable(refresher):
                    refresher("interactions", source="highlight_contact_empty")
                else:
                    self.view.refresh_crystal_overlay(render=True, source="highlight_contact_empty")
                self._set_crystal_overlay_status("ハイライトcontactの結果がないため、表示だけを有効化できません。", 3500)
            else:
                self.view.set_crystal_highlight_contacts(contacts, visible=bool(value))
        elif key == "crystal_overlay.ellipsoid_visible":
            self.view.set_crystal_ellipsoid_visible(bool(value))
        elif key == "crystal_overlay.ellipsoid_probability":
            self.view.set_crystal_ellipsoid_probability(int(value))
        elif key == "crystal_overlay.ellipsoid_style":
            setter = getattr(self.view, "set_crystal_ellipsoid_style", None)
            if callable(setter):
                setter(str(value))
        elif key == "crystal_overlay.miller_plane_visible":
            if bool(value):
                if getattr(self.view, "crystal_miller_plane", None) is None:
                    try:
                        from molecule_editor.crystal.analysis_suite import miller_plane_state_from_hkl

                        analysis_values = self._effective_analysis_settings(mol) if hasattr(self, "_effective_analysis_settings") else {}
                        state = miller_plane_state_from_hkl(str(analysis_values.get("analysis.miller_hkl", "1 0 0") or "1 0 0"))
                        if state.visible:
                            self.view.set_crystal_miller_plane(*state.hkl)
                        else:
                            self._set_crystal_overlay_status(state.warning or "Miller面の条件が未設定です。", 3500)
                    except Exception:
                        self._set_crystal_overlay_status("Miller面の条件が未設定のため、設定ダイアログで面を指定してください。", 3500)
                else:
                    refresher = getattr(self.view, "_request_crystal_overlay_category_refresh", None)
                    if callable(refresher):
                        refresher("miller_plane", source="miller_plane_visible")
                    else:
                        self.view.refresh_crystal_overlay(render=True, source="miller_plane_visible")
            else:
                self.view.clear_crystal_miller_plane()
        elif key == "crystal_overlay.void_visible":
            params = self._void_parameters_from_analysis_settings(mol) if hasattr(self, "_void_parameters_from_analysis_settings") else None
            self.view.set_crystal_void_visible(
                bool(value),
                probe_radius=getattr(params, "probe_radius", None),
                grid=getattr(params, "grid_resolution", None),
                threshold=getattr(params, "threshold", None),
                surface_style=getattr(params, "surface_style", None),
            )
        elif key == "crystal_overlay.polyhedra_enabled":
            opts = self._polyhedra_options_from_analysis_settings(mol) if hasattr(self, "_polyhedra_options_from_analysis_settings") else None
            self.view.set_crystal_polyhedra_enabled(
                bool(value),
                center_elements=",".join(getattr(opts, "center_elements", ("*",))),
                ligand_elements=",".join(getattr(opts, "ligand_elements", ("*",))),
                min_distance=getattr(opts, "min_distance", None),
                max_distance=getattr(opts, "max_distance", None),
            )
        elif key == "crystal_overlay.morphology_visible":
            opts = self._morphology_options_from_analysis_settings(mol) if hasattr(self, "_morphology_options_from_analysis_settings") else None
            self.view.set_crystal_morphology_visible(bool(value), max_index=getattr(opts, "max_index", None))

    def _apply_crystal_overlay_settings_for_molecule(self, mol: Molecule | None) -> None:
        if mol is None or not self._is_crystal_molecule(mol):
            return
        values = self._effective_crystal_overlay_settings(mol)
        if not values:
            return
        for key in getattr(self.settings_registry, "keys_for_section", lambda _s: values.keys())("crystal_overlay"):
            if key in values:
                self._apply_crystal_overlay_setting_to_view(key, values[key], mol)
        self._sync_crystal_overlay_actions(values)
        self._sync_crystal_overlay_tool_area_controls_safe()

    def _sync_crystal_overlay_actions(self, values: dict[str, Any] | None = None) -> None:
        if values is None:
            values = self._effective_crystal_overlay_settings(getattr(self.view, "molecule", None))
        for action_attr, key in _ACTION_SETTING_PAIRS:
            action = getattr(self, action_attr, None)
            if action is None or key not in values:
                continue
            blocker = QtCore.QSignalBlocker(action)
            try:
                action.setChecked(bool(values.get(key)))
            finally:
                del blocker

    def _set_crystal_overlay_runtime_setting(self, key: str, value: object) -> None:
        mol = getattr(self.view, "molecule", None)
        try:
            normalized = self._write_crystal_overlay_setting(key, value, target=SettingsWriteTarget.RUNTIME)
            self._mark_crystal_overlay_runtime_dirty_for_non_active(mol)
        except Exception as exc:
            self._set_crystal_overlay_status(f"結晶オーバーレイ設定を変更できません: {exc}", 5000)
            return
        if mol is not None and self._is_crystal_molecule(mol) and self._crystal_overlay_section_uses_structure_override(mol):
            self._notify_crystal_overlay_runtime_ignored_for_structure_override()
            self._apply_crystal_overlay_settings_for_molecule(mol)
            return
        self._apply_crystal_overlay_setting_to_view(key, normalized, mol)
        self._sync_crystal_overlay_actions()
        self._sync_crystal_overlay_tool_area_controls_safe()

    def _set_crystal_overlay_scoped_setting(self, key: str, value: object) -> None:
        mol = getattr(self.view, "molecule", None)
        if mol is None or not self._is_crystal_molecule(mol):
            return
        target = self._crystal_overlay_tool_target(mol)
        try:
            normalized = self._write_crystal_overlay_setting(key, value, target=target, molecule=mol)
            if target is SettingsWriteTarget.RUNTIME:
                self._mark_crystal_overlay_runtime_dirty_for_non_active(mol)
        except Exception as exc:
            self._set_crystal_overlay_status(f"結晶オーバーレイ設定を変更できません: {exc}", 5000)
            return
        self._apply_crystal_overlay_setting_to_view(key, normalized, mol)
        self._sync_crystal_overlay_actions()
        self._sync_crystal_overlay_tool_area_controls_safe()
        if target is SettingsWriteTarget.STRUCTURE:
            self._set_crystal_overlay_status("この構造の結晶オーバーレイ設定を更新しました", 2500)
        else:
            self._set_crystal_overlay_status("全体結晶オーバーレイ設定を更新しました", 2500)

    def _toggle_crystal_overlay_structure_override(self, checked: bool) -> None:
        mol = getattr(self.view, "molecule", None)
        if mol is None or not self._is_crystal_molecule(mol):
            return
        writer = getattr(self, "settings_writer", None)
        if writer is None:
            return
        try:
            if bool(checked):
                writer.enable_structure_override_from_runtime(mol, "crystal_overlay", preserve_existing=True)
                message = "結晶オーバーレイの個別設定を有効にしました"
            else:
                writer.disable_structure_override(mol, "crystal_overlay")
                message = "結晶オーバーレイを全体設定に追従させました"
        except Exception as exc:
            self._set_crystal_overlay_status(f"結晶オーバーレイの適用元を変更できません: {exc}", 5000)
            return
        self._apply_crystal_overlay_settings_for_molecule(mol)
        self._sync_crystal_overlay_tool_area_controls_safe()
        self._set_crystal_overlay_status(message, 3000)

    def _reset_crystal_overlay_tool_section_to_persistent(self) -> None:
        mol = getattr(self.view, "molecule", None)
        if mol is None or not self._is_crystal_molecule(mol):
            return
        writer = getattr(self, "settings_writer", None)
        if writer is None:
            return
        target = self._crystal_overlay_tool_target(mol)
        try:
            writer.reset_section_to_persistent("crystal_overlay", target=target, molecule=mol if target is SettingsWriteTarget.STRUCTURE else None)
            if target is SettingsWriteTarget.RUNTIME:
                self._mark_crystal_overlay_runtime_dirty_for_non_active(mol)
        except Exception as exc:
            self._set_crystal_overlay_status(f"結晶オーバーレイ設定を既定値に戻せません: {exc}", 5000)
            return
        self._apply_crystal_overlay_settings_for_molecule(mol)
        if target is SettingsWriteTarget.STRUCTURE:
            self._set_crystal_overlay_status("この構造の結晶オーバーレイ設定を起動時既定値に戻しました", 3000)
        else:
            self._set_crystal_overlay_status("全体結晶オーバーレイ設定を起動時既定値に戻しました", 3000)

    def _sync_crystal_overlay_tool_area_controls_safe(self) -> None:
        sync = getattr(self, "_sync_crystal_overlay_tool_area_controls", None)
        if callable(sync):
            try:
                sync()
            except Exception:
                pass
