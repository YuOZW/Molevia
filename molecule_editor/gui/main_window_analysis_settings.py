from __future__ import annotations

from typing import Any

from molecule_editor.core.models import Molecule
from molecule_editor.settings import SettingScope, SettingsWriteTarget
from molecule_editor.settings.dirty import invalidation_categories_for_settings, mark_molecule_dirty


class MainWindowAnalysisSettingsMixin:
    """Scoped settings bridge for crystal analysis parameters."""

    def _current_analysis_scope(self, mol: Molecule | None = None) -> SettingScope:
        if mol is None:
            mol = getattr(self.view, "molecule", None)
        resolver = getattr(self, "settings_resolver", None)
        if resolver is None:
            return SettingScope.RUNTIME
        try:
            return resolver.section_scope(mol, "analysis")
        except Exception:
            return SettingScope.RUNTIME

    def _analysis_section_uses_structure_override(self, mol: Molecule | None = None) -> bool:
        return self._current_analysis_scope(mol) is SettingScope.STRUCTURE

    def _analysis_tool_target(self, mol: Molecule | None = None) -> SettingsWriteTarget:
        return SettingsWriteTarget.STRUCTURE if self._analysis_section_uses_structure_override(mol) else SettingsWriteTarget.RUNTIME

    def _effective_analysis_settings(self, mol: Molecule | None) -> dict[str, Any]:
        resolver = getattr(self, "settings_resolver", None)
        if resolver is None:
            return {}
        try:
            return resolver.resolve_section("analysis", mol)
        except Exception:
            return {}

    def _set_analysis_status(self, message: str, timeout: int = 4000) -> None:
        try:
            self.statusBar().showMessage(message, timeout)
        except Exception:
            pass

    def _analysis_dirty_categories_for_keys(self, keys) -> set[str]:  # noqa: ANN001
        registry = getattr(self, "settings_registry", None)
        if registry is None:
            return {"analysis"}
        try:
            return invalidation_categories_for_settings(keys, registry)
        except Exception:
            return {"analysis"}

    def _mark_analysis_runtime_dirty_for_followers(self, keys, active_mol: Molecule | None = None) -> None:  # noqa: ANN001
        categories = self._analysis_dirty_categories_for_keys(keys)
        if not categories:
            return
        for mol in list(getattr(self, "molecules", [])):
            if not self._is_crystal_molecule(mol):
                continue
            if self._analysis_section_uses_structure_override(mol):
                continue
            try:
                mark_molecule_dirty(mol, categories)
            except Exception:
                pass
        if active_mol is not None and self._is_crystal_molecule(active_mol) and not self._analysis_section_uses_structure_override(active_mol):
            try:
                mark_molecule_dirty(active_mol, categories)
            except Exception:
                pass

    def _write_analysis_setting(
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

    def _set_analysis_runtime_setting(self, key: str, value: object) -> None:
        mol = getattr(self.view, "molecule", None)
        try:
            normalized = self._write_analysis_setting(key, value, target=SettingsWriteTarget.RUNTIME)
            self._mark_analysis_runtime_dirty_for_followers([key], mol)
        except Exception as exc:
            self._set_analysis_status(f"解析条件を変更できません: {exc}", 5000)
            return
        if mol is not None and self._is_crystal_molecule(mol) and self._analysis_section_uses_structure_override(mol):
            self._set_analysis_status("この構造は解析条件の個別設定が有効です。全体設定の変更は反映されません。", 5000)
        self._sync_analysis_tool_area_controls_safe()
        return normalized

    def _set_analysis_scoped_setting(self, key: str, value: object) -> Any:
        mol = getattr(self.view, "molecule", None)
        if mol is None or not self._is_crystal_molecule(mol):
            return value
        target = self._analysis_tool_target(mol)
        try:
            normalized = self._write_analysis_setting(key, value, target=target, molecule=mol)
            if target is SettingsWriteTarget.RUNTIME:
                self._mark_analysis_runtime_dirty_for_followers([key], mol)
        except Exception as exc:
            self._set_analysis_status(f"解析条件を変更できません: {exc}", 5000)
            return value
        self._sync_analysis_tool_area_controls_safe()
        if target is SettingsWriteTarget.STRUCTURE:
            self._set_analysis_status("この構造の解析条件を更新しました", 2500)
        else:
            self._set_analysis_status("全体解析条件を更新しました", 2500)
        return normalized

    def _toggle_analysis_structure_override(self, checked: bool) -> None:
        mol = getattr(self.view, "molecule", None)
        if mol is None or not self._is_crystal_molecule(mol):
            return
        writer = getattr(self, "settings_writer", None)
        if writer is None:
            return
        try:
            if bool(checked):
                writer.enable_structure_override_from_runtime(mol, "analysis", preserve_existing=True)
                message = "解析条件の個別設定を有効にしました"
            else:
                writer.disable_structure_override(mol, "analysis")
                message = "解析条件を全体設定に追従させました"
        except Exception as exc:
            self._set_analysis_status(f"解析条件の適用元を変更できません: {exc}", 5000)
            return
        self._sync_analysis_tool_area_controls_safe()
        self._set_analysis_status(message, 3000)

    def _reset_analysis_tool_section_to_persistent(self) -> None:
        mol = getattr(self.view, "molecule", None)
        if mol is None or not self._is_crystal_molecule(mol):
            return
        writer = getattr(self, "settings_writer", None)
        if writer is None:
            return
        target = self._analysis_tool_target(mol)
        try:
            updated = writer.reset_section_to_persistent("analysis", target=target, molecule=mol if target is SettingsWriteTarget.STRUCTURE else None)
            if target is SettingsWriteTarget.RUNTIME:
                self._mark_analysis_runtime_dirty_for_followers(updated.keys(), mol)
        except Exception as exc:
            self._set_analysis_status(f"解析条件を既定値に戻せません: {exc}", 5000)
            return
        self._sync_analysis_tool_area_controls_safe()
        if target is SettingsWriteTarget.STRUCTURE:
            self._set_analysis_status("この構造の解析条件を起動時既定値に戻しました", 3000)
        else:
            self._set_analysis_status("全体解析条件を起動時既定値に戻しました", 3000)

    def _sync_analysis_tool_area_controls_safe(self) -> None:
        sync = getattr(self, "_sync_analysis_tool_area_controls", None)
        if callable(sync):
            try:
                sync()
            except Exception:
                pass

    def _xrd_options_from_analysis_settings(self, mol: Molecule | None = None):  # noqa: ANN201
        if mol is None:
            mol = getattr(self.view, "molecule", None)
        values = self._effective_analysis_settings(mol)
        from molecule_editor.crystal import PowderXrdOptions

        return PowderXrdOptions(
            wavelength=float(values.get("analysis.xrd_wavelength", 1.5406)),
            two_theta_max=float(values.get("analysis.xrd_two_theta_max", 60.0)),
            fwhm=float(values.get("analysis.xrd_fwhm", 0.15)),
        ).clipped()

    def _void_options_from_analysis_settings(self, mol: Molecule | None = None):  # noqa: ANN201
        if mol is None:
            mol = getattr(self.view, "molecule", None)
        values = self._effective_analysis_settings(mol)
        from molecule_editor.crystal import VoidSurfaceOptions

        return VoidSurfaceOptions(
            probe_radius=float(values.get("analysis.void_probe_radius", 1.2)),
            grid_resolution=int(values.get("analysis.void_grid", 28)),
        ).clipped()

    def _void_parameters_from_analysis_settings(self, mol: Molecule | None = None):  # noqa: ANN201
        if mol is None:
            mol = getattr(self.view, "molecule", None)
        values = self._effective_analysis_settings(mol)
        from molecule_editor.crystal.analysis_suite import VoidAnalysisParameters

        return VoidAnalysisParameters(
            probe_radius=float(values.get("analysis.void_probe_radius", 1.2)),
            grid_resolution=int(values.get("analysis.void_grid", 28)),
            threshold=float(values.get("analysis.void_threshold", 0.0)),
            surface_style=str(values.get("analysis.void_surface_style", "surface") or "surface"),
        ).clipped()

    def _polyhedra_options_from_analysis_settings(self, mol: Molecule | None = None):  # noqa: ANN201
        if mol is None:
            mol = getattr(self.view, "molecule", None)
        values = self._effective_analysis_settings(mol)
        from molecule_editor.crystal.analysis_suite import PolyhedraSelectionOptions

        return PolyhedraSelectionOptions(
            center_elements=str(values.get("analysis.polyhedra_center_elements", "*") or "*"),
            ligand_elements=str(values.get("analysis.polyhedra_ligand_elements", "*") or "*"),
            min_distance=float(values.get("analysis.polyhedra_min_distance", 1.4)),
            max_distance=float(values.get("analysis.polyhedra_max_distance", 3.1)),
        ).clipped()

    def _morphology_options_from_analysis_settings(self, mol: Molecule | None = None):  # noqa: ANN201
        if mol is None:
            mol = getattr(self.view, "molecule", None)
        values = self._effective_analysis_settings(mol)
        from molecule_editor.crystal.analysis_suite import MorphologyOptions

        return MorphologyOptions(max_index=int(values.get("analysis.morphology_max_index", 3))).clipped()

    def _custom_contact_options_from_analysis_settings(self, mol: Molecule | None = None) -> dict[str, Any]:
        if mol is None:
            mol = getattr(self.view, "molecule", None)
        values = self._effective_analysis_settings(mol)
        dmin = float(values.get("analysis.custom_contact_min", 0.0))
        dmax = float(values.get("analysis.custom_contact_max", 4.0))
        return {
            "element1": str(values.get("analysis.custom_contact_element1", "*") or "*"),
            "element2": str(values.get("analysis.custom_contact_element2", "*") or "*"),
            "min_distance": min(dmin, dmax),
            "max_distance": max(dmin, dmax),
            "include_intramolecular": bool(values.get("analysis.custom_contact_include_intra", False)),
            "exclude_bonded": bool(values.get("analysis.custom_contact_exclude_bonded", True)),
        }

    def _interaction_grow_options_from_analysis_settings(self, mol: Molecule | None = None) -> dict[str, Any]:
        if mol is None:
            mol = getattr(self.view, "molecule", None)
        values = self._effective_analysis_settings(mol)
        return {
            "radius": float(values.get("analysis.interaction_grow_radius", 8.0)),
            "generations": int(values.get("analysis.interaction_grow_generations", 1)),
        }
