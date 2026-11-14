from __future__ import annotations

from typing import Any

from PySide6 import QtWidgets

from molecule_editor.gui.message_boxes import safe_warning

from molecule_editor.config.constants import CRYSTAL_VIEW_LABELS
from molecule_editor.core.models import Molecule
from molecule_editor.core.molecule_io import molecule_summary_text
from molecule_editor.crystal.models import CrystalStructure
from molecule_editor.settings import DisplayGeometryCacheKey, SettingScope, SettingsWriteTarget
from molecule_editor.settings.dirty import invalidation_categories_for_settings, mark_molecule_dirty, clear_molecule_dirty

_RAW_TO_NORMAL_MODE = {
    "asu_symmetry": "asymmetric",
    "asu_symmetry_packing_1x1x1": "packing_1x1x1",
    "asu_symmetry_packing_2x2x2": "packing_2x2x2",
    "asu_symmetry_packing_3x3x3": "packing_3x3x3",
    "asu_symmetry_packing_custom": "packing_custom",
}
_NORMAL_TO_RAW_MODE = {
    "asymmetric": "asu_symmetry",
    "unit_cell": "asu_symmetry",
    "packing_1x1x1": "asu_symmetry_packing_1x1x1",
    "packing_2x2x2": "asu_symmetry_packing_2x2x2",
    "packing_3x3x3": "asu_symmetry_packing_3x3x3",
    "packing_custom": "asu_symmetry_packing_custom",
}
_CUSTOM_MODES = {"packing_custom", "asu_symmetry_packing_custom"}


def _counts_from_range(value: object) -> tuple[int, int, int]:
    if value is None:
        return (1, 1, 1)
    try:
        ranges = tuple(tuple(int(v) for v in pair) for pair in value)  # type: ignore[arg-type]
        if len(ranges) != 3 or any(len(pair) != 2 for pair in ranges):
            return (1, 1, 1)
        counts = []
        for start, stop in ranges:
            counts.append(max(1, min(8, int(stop) - int(start))))
        return (counts[0], counts[1], counts[2])
    except Exception:
        return (1, 1, 1)


def _range_from_counts(a: int, b: int, c: int) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int]]:
    return ((0, max(1, min(8, int(a)))), (0, max(1, min(8, int(b)))), (0, max(1, min(8, int(c)))))


def _is_raw_mode(mode: str) -> bool:
    return str(mode).startswith("asu_symmetry")


class MainWindowCrystalSettingsMixin:
    """Scoped settings bridge for crystal display and packing options.

    This mixin intentionally handles only crystal display parameters that change
    the displayed geometry.  Interaction overlays and analysis outputs remain on
    their legacy paths until later scoped-settings phases.
    """

    def _current_crystal_scope(self, mol: Molecule | None = None) -> SettingScope:
        if mol is None:
            mol = getattr(self.view, "molecule", None)
        resolver = getattr(self, "settings_resolver", None)
        if resolver is None:
            return SettingScope.RUNTIME
        try:
            return resolver.section_scope(mol, "crystal")
        except Exception:
            return SettingScope.RUNTIME

    def _crystal_section_uses_structure_override(self, mol: Molecule | None = None) -> bool:
        return self._current_crystal_scope(mol) is SettingScope.STRUCTURE

    def _has_crystal_display_source(self, mol: Molecule | None) -> bool:
        """Return True when scoped crystal display regeneration is safe.

        Some tests and legacy flows annotate a molecule as a crystal document for
        projection/menu behavior before a full CrystalStructure object is attached.
        Those objects should still be treated as crystal-like documents by UI state
        code, but they cannot be regenerated through the crystal packing helpers.
        Calling those helpers would raise and, in GUI tests, can block forever on a
        modal warning dialog.
        """

        return bool(mol is not None and isinstance(getattr(mol, "metadata", {}).get("crystal_structure"), CrystalStructure))

    def _notify_crystal_runtime_ignored_for_structure_override(self) -> None:
        try:
            self.statusBar().showMessage("この構造は結晶表示の個別設定が有効です。全体設定の変更は反映されません。", 5000)
        except Exception:
            pass

    def _mark_crystal_runtime_dirty_for_non_active(self, active_mol: Molecule | None = None) -> None:
        registry = getattr(self, "settings_registry", None)
        if registry is None:
            return
        try:
            categories = invalidation_categories_for_settings(registry.keys_for_section("crystal"), registry)
        except Exception:
            categories = {"crystal_geometry", "camera_plan"}
        for mol in list(getattr(self, "molecules", [])):
            if mol is active_mol:
                continue
            if not self._is_crystal_molecule(mol):
                continue
            if self._crystal_section_uses_structure_override(mol):
                continue
            try:
                mark_molecule_dirty(mol, categories)
            except Exception:
                pass

    def _crystal_values_for_mode(self, mode: str, packing_range: object | None = None) -> dict[str, Any]:
        mode = str(mode)
        if mode not in CRYSTAL_VIEW_LABELS and mode not in _CUSTOM_MODES:
            mode = "asymmetric"
        values: dict[str, Any] = {
            "crystal.display_mode": mode,
            "crystal.raw_asu_symmetry_expansion": _is_raw_mode(mode),
            "crystal.molecule_preserving_packing": not _is_raw_mode(mode),
        }
        if packing_range is not None:
            values["crystal.packing_range"] = packing_range
        elif mode == "packing_1x1x1" or mode == "asu_symmetry_packing_1x1x1":
            values["crystal.packing_range"] = _range_from_counts(1, 1, 1)
        elif mode == "packing_2x2x2" or mode == "asu_symmetry_packing_2x2x2":
            values["crystal.packing_range"] = _range_from_counts(2, 2, 2)
        elif mode == "packing_3x3x3" or mode == "asu_symmetry_packing_3x3x3":
            values["crystal.packing_range"] = _range_from_counts(3, 3, 3)
        return values

    def _write_crystal_values_for_active_scope(self, mol: Molecule, values: dict[str, Any]) -> None:
        writer = getattr(self, "settings_writer", None)
        if writer is None:
            return
        target = SettingsWriteTarget.STRUCTURE if self._crystal_section_uses_structure_override(mol) else SettingsWriteTarget.RUNTIME
        writer.write_section("crystal", values, target=target, molecule=mol if target is SettingsWriteTarget.STRUCTURE else None)
        if target is SettingsWriteTarget.RUNTIME:
            self._mark_crystal_runtime_dirty_for_non_active(mol)

    def _set_crystal_runtime_values(self, values: dict[str, Any], *, active_mol: Molecule | None = None) -> None:
        writer = getattr(self, "settings_writer", None)
        if writer is None:
            return
        writer.write_section("crystal", values, target=SettingsWriteTarget.RUNTIME)
        self._mark_crystal_runtime_dirty_for_non_active(active_mol)


    def _display_geometry_cache_key(self, mol: Molecule, values: dict[str, Any], *, mode: str, packing_range: object | None = None) -> DisplayGeometryCacheKey:
        cache_values = dict(values)
        cache_values["crystal.display_mode"] = mode
        if packing_range is not None:
            cache_values["crystal.packing_range"] = packing_range
        return DisplayGeometryCacheKey.from_crystal_settings(
            mol,
            cache_values,
            normalized_mode=mode,
            normalized_packing_range=packing_range,
        )

    def _copy_cached_display_geometry_to_molecule(self, mol: Molecule, key: DisplayGeometryCacheKey) -> bool:
        cache = getattr(self, "display_geometry_cache", None)
        if cache is None:
            return False
        item = cache.get(key)
        if item is None:
            return False
        try:
            from molecule_editor.crystal.packing import _copy_keep_metadata

            cached_mol = item.clone_molecule()
            # A cache entry for crystal display geometry must retain the source
            # CrystalStructure.  Older/bad cache entries or pseudo-crystal test
            # objects without a source are ignored so they cannot erase the
            # active molecule's source metadata and later force modal error
            # dialogs in offscreen tests.
            if not isinstance(cached_mol.metadata.get("crystal_structure"), CrystalStructure):
                return False
            _copy_keep_metadata(mol, cached_mol)
            mol.metadata["display_geometry_cache_hit"] = True
            return True
        except Exception:
            return False

    def _store_display_geometry_cache(self, mol: Molecule, key: DisplayGeometryCacheKey) -> None:
        cache = getattr(self, "display_geometry_cache", None)
        if cache is None:
            return
        try:
            cache.put(key, mol)
            mol.metadata["display_geometry_cache_hit"] = False
        except Exception:
            pass

    def _effective_crystal_settings(self, mol: Molecule | None) -> dict[str, Any]:
        resolver = getattr(self, "settings_resolver", None)
        if resolver is None or mol is None:
            return {}
        try:
            return resolver.resolve_section("crystal", mol)
        except Exception:
            return {}

    def _apply_crystal_display_from_values(self, mol: Molecule, values: dict[str, Any], *, reset_camera: bool = False, status: str = "") -> bool:
        if mol is None or not self._is_crystal_molecule(mol) or not self._has_crystal_display_source(mol):
            return False
        source_crystal = mol.metadata.get("crystal_structure")
        mode = str(values.get("crystal.display_mode") or "asymmetric")
        raw_flag = (bool(values.get("crystal.raw_asu_symmetry_expansion", False)) or _is_raw_mode(mode))
        if raw_flag:
            mode = _NORMAL_TO_RAW_MODE.get(mode, mode)
        else:
            mode = _RAW_TO_NORMAL_MODE.get(mode, mode)
        packing_range = values.get("crystal.packing_range")
        color_by_molecule = bool(mol.metadata.get("crystal_color_by_molecule", False))
        initial_display_reusable = (
            bool(mol.metadata.get("cif_initial_display_light"))
            and mode == "asymmetric"
            and str(mol.metadata.get("crystal_display_mode") or "") == "asymmetric"
            and bool(mol.metadata.get("crystal_color_by_molecule", False)) == color_by_molecule
            and not raw_flag
        )
        cache_key = self._display_geometry_cache_key(mol, values, mode=mode, packing_range=packing_range)
        used_cache = initial_display_reusable or self._copy_cached_display_geometry_to_molecule(mol, cache_key)
        if initial_display_reusable:
            mol.metadata["cif_initial_display_reused"] = True
        if not used_cache:
            try:
                # Build from the captured CrystalStructure object instead of
                # calling apply_* helpers that re-read mol.metadata.  The
                # scoped-settings/cache path may temporarily replace display
                # metadata while keeping the source crystal separately; using
                # the captured source prevents false "CrystalStructure missing"
                # errors and avoids modal warning dialogs in offscreen tests.
                from molecule_editor.crystal.packing import _copy_keep_metadata, build_display_molecule

                if mode == "packing_custom":
                    from molecule_editor.crystal.custom_packing import build_packing_molecule

                    new_mol = build_packing_molecule(
                        source_crystal,
                        *_counts_from_range(packing_range),
                        color_by_molecule=color_by_molecule,
                    )
                elif mode == "asu_symmetry_packing_custom":
                    from molecule_editor.crystal.raw_symmetry import build_raw_asu_symmetry_packing_molecule

                    new_mol = build_raw_asu_symmetry_packing_molecule(
                        source_crystal,
                        *_counts_from_range(packing_range),
                        color_by_molecule=color_by_molecule,
                    )
                elif mode in CRYSTAL_VIEW_LABELS:
                    new_mol = build_display_molecule(source_crystal, mode, color_by_molecule=color_by_molecule)
                else:
                    new_mol = build_display_molecule(source_crystal, "asymmetric", color_by_molecule=color_by_molecule)
                _copy_keep_metadata(mol, new_mol)
            except Exception as exc:
                safe_warning(self, "結晶表示エラー", str(exc))
                return False
            self._store_display_geometry_cache(mol, cache_key)
        if isinstance(source_crystal, CrystalStructure) and not isinstance(mol.metadata.get("crystal_structure"), CrystalStructure):
            mol.metadata["crystal_structure"] = source_crystal

        # Store the normalized effective values after the legacy crystal display
        # helpers replace mol.metadata.
        try:
            writer = getattr(self, "settings_writer", None)
            if writer is not None:
                writer.write_section(
                    "crystal",
                    self._crystal_values_for_mode(mode, packing_range),
                    target=SettingsWriteTarget.STRUCTURE if self._crystal_section_uses_structure_override(mol) else SettingsWriteTarget.RUNTIME,
                    molecule=mol if self._crystal_section_uses_structure_override(mol) else None,
                )
        except Exception:
            pass
        try:
            clear_molecule_dirty(mol, {"crystal_geometry", "camera_plan"})
        except Exception:
            pass
        return True

    def _apply_crystal_settings_for_molecule(self, mol: Molecule | None, *, reset_camera: bool = False, refresh_view: bool = False, status: str = "") -> bool:
        if mol is None or not self._is_crystal_molecule(mol) or not self._has_crystal_display_source(mol):
            return False
        values = self._effective_crystal_settings(mol)
        if not values:
            return False
        before_mode = str(mol.metadata.get("crystal_display_mode") or "")
        before_counts = tuple(mol.metadata.get("crystal_packing_counts") or ())
        if not self._apply_crystal_display_from_values(mol, values, reset_camera=reset_camera, status=status):
            return False
        if refresh_view:
            self._refresh_after_crystal_view_mutation(mol, status, reset_camera=reset_camera)
        else:
            try:
                self._sync_crystal_actions(mol)
            except Exception:
                pass
        return before_mode != str(mol.metadata.get("crystal_display_mode") or "") or before_counts != tuple(mol.metadata.get("crystal_packing_counts") or ())

    def _set_crystal_display_mode(self, mode: str) -> None:
        mol = self.view.molecule
        if mol is None or not self._is_crystal_molecule(mol):
            return
        values = self._crystal_values_for_mode(mode)
        if self._crystal_section_uses_structure_override(mol):
            try:
                writer = getattr(self, "settings_writer", None)
                if writer is not None:
                    writer.write_section("crystal", values, target=SettingsWriteTarget.RUNTIME)
                self._mark_crystal_runtime_dirty_for_non_active(mol)
            except Exception:
                pass
            self._notify_crystal_runtime_ignored_for_structure_override()
            self._sync_crystal_tool_area_controls_safe()
            return
        try:
            self._set_crystal_runtime_values(values, active_mol=mol)
        except Exception:
            pass
        if not self._apply_crystal_display_from_values(mol, values):
            return
        label = mol.metadata.get("crystal_display_label", mode)
        self._refresh_after_crystal_view_mutation(mol, f"結晶表示を {label} に切り替えました", reset_camera=False)

    def _sync_crystal_tool_area_controls_safe(self) -> None:
        sync = getattr(self, "_sync_crystal_tool_area_controls", None)
        if callable(sync):
            try:
                sync()
            except Exception:
                pass
