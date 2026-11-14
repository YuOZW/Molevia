from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.core.models import Molecule
from molecule_editor.core.documents import clone_as_editable_molecule, document_kind_for_molecule, DocumentKind
from molecule_editor.core.structure_sets import StructureSet, clone_as_editable_structure_set
from molecule_editor.gui.file_dialogs import get_open_file_name, get_save_file_name
from molecule_editor.gui.main_window_constants import STRUCTURE_SET_ROLE
from molecule_editor.gui.workflow_context_menu import (
    EDITABLE_COPY_ACTION_ID,
    EDITABLE_COPY_ACTION_TEXT,
    WorkflowContextAction,
    canonical_workflow_action_id,
    workflow_context_actions_for_molecule,
)
from molecule_editor.settings import SettingScope, SettingsWriteTarget
from molecule_editor.settings.dirty import invalidation_categories_for_settings, mark_molecule_dirty
from molecule_editor.settings.structure_profile import StructureSettingsProfile


class MainWindowSettingsScopeBulkMixin:
    """Tree context-menu operations for section-scoped settings.

    1.1.61 intentionally implements the context menu first.  The operations are
    written as small public-ish helpers so tests and a later inspector dialog can
    reuse exactly the same behavior.
    """

    def _install_settings_scope_tree_context_menu(self) -> None:
        tree = getattr(self, "tree", None)
        if tree is None:
            return
        try:
            tree.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
            tree.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
            tree.customContextMenuRequested.connect(self._show_settings_scope_tree_context_menu)
        except Exception:
            pass

    def _install_workflow_view_context_menu(self) -> None:
        view = getattr(self, "view", None)
        if view is None:
            return
        targets = [view]
        vtk_widget = getattr(view, "vtk_widget", None)
        if vtk_widget is not None:
            targets.append(vtk_widget)
        for target in targets:
            try:
                target.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
                target.customContextMenuRequested.connect(
                    lambda pos, t=target: self._show_workflow_view_context_menu(t, pos)
                )
            except Exception:
                pass

    def _current_scope_molecule(self) -> Molecule | None:
        tree = getattr(self, "tree", None)
        if tree is None:
            return None
        item = tree.currentItem()
        if item is None:
            return None
        try:
            idx = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
            if idx is None:
                return None
            return getattr(self, "molecules", [])[int(idx)]
        except Exception:
            return None

    def _sync_structure_scope_widget(self) -> None:
        box = getattr(self, "structure_scope_override_box", None)
        label = getattr(self, "structure_scope_status_label", None)
        if box is None or label is None:
            return
        mol = self._current_scope_molecule()
        sections = self._settings_scope_sections_for_molecule(mol) if mol is not None else ()
        enabled = bool(mol is not None and sections)
        all_structure = False
        partial_structure = False
        if enabled:
            try:
                profile = StructureSettingsProfile(mol, getattr(self, "settings_registry", None))
                states = [profile.get_section_scope(section) is SettingScope.STRUCTURE for section in sections]
                all_structure = bool(states and all(states))
                partial_structure = bool(any(states) and not all_structure)
            except Exception:
                all_structure = False
                partial_structure = False
        blocker = QtCore.QSignalBlocker(box)
        try:
            box.setEnabled(enabled)
            box.setTristate(False)
            box.setChecked(all_structure)
        finally:
            del blocker
        if not enabled:
            label.setText("現在: 対象構造なし")
        elif all_structure:
            label.setText("現在: この構造だけ")
        elif partial_structure:
            label.setText("現在: 一部だけ個別設定")
        else:
            label.setText("現在: 全体設定に追従")

    def _on_structure_scope_override_toggled(self, checked: bool) -> None:
        mol = self._current_scope_molecule()
        if mol is None:
            self._sync_structure_scope_widget()
            return
        if checked:
            self.bulk_enable_structure_settings((mol,))
        else:
            self.bulk_set_molecules_follow_runtime((mol,))
        self._sync_structure_scope_widget()

    def create_editable_copy_from_molecule(self, mol: Molecule, *, activate: bool = True) -> Molecule:
        clone = clone_as_editable_molecule(mol)
        self._add_molecule(clone, activate=activate)
        try:
            self.statusBar().showMessage("構造編集用コピーを作成しました", 4000)
        except Exception:
            pass
        return clone

    def _show_settings_scope_tree_context_menu(self, pos: QtCore.QPoint) -> None:
        tree = getattr(self, "tree", None)
        if tree is None:
            return
        item = tree.itemAt(pos)
        structure_set = getattr(self, "_structure_set_for_tree_item", lambda _item: None)(item)
        is_set_root = bool(getattr(self, "_is_structure_set_root_item", lambda _item: False)(item))
        # A source-set child remains a normal read-only frame: preserve its
        # established single-structure editable-copy workflow.  Only roots,
        # and all nodes of an editable set, use the set-specific menu.
        if structure_set is not None and (is_set_root or structure_set.editable):
            menu = QtWidgets.QMenu(self)
            menu.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose, True)
            self._add_structure_set_context_actions(menu, item, structure_set)
            menu.exec(tree.viewport().mapToGlobal(pos))
            return
        molecules = self._settings_scope_tree_molecules(item)
        if not molecules:
            return
        menu = QtWidgets.QMenu(self)
        menu.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose, True)

        workflow_has_copy_action = False
        if len(molecules) == 1:
            self._add_workflow_context_actions_to_menu(menu, molecules[0])
            workflow_has_copy_action = self._menu_has_editable_copy_action(menu)
            if menu.actions():
                menu.addSeparator()

        self._add_settings_scope_context_actions_to_menu(
            menu,
            molecules,
            include_editable_copy=not workflow_has_copy_action,
        )

        menu.exec(tree.viewport().mapToGlobal(pos))

    def _add_structure_set_context_actions(
        self, menu: QtWidgets.QMenu, item: QtWidgets.QTreeWidgetItem, structure_set: StructureSet
    ) -> None:
        is_root = bool(getattr(self, "_is_structure_set_root_item", lambda _item: False)(item))
        if not structure_set.editable:
            if is_root:
                action = menu.addAction("複数構造の編集用コピーを作成")
                action.triggered.connect(lambda _checked=False, s=structure_set: self.create_editable_copy_from_structure_set(s))
            return
        if is_root:
            add_loaded = menu.addAction("開いている構造をこのセットへ追加...")
            add_file = menu.addAction("ファイルから構造をこのセットへ追加...")
            save_action = menu.addAction("この編集用セットをXYZとして保存...")
            add_loaded.triggered.connect(lambda _checked=False, s=structure_set: self._add_loaded_molecule_to_structure_set(s))
            add_file.triggered.connect(lambda _checked=False, s=structure_set: self._add_file_molecules_to_structure_set(s))
            save_action.triggered.connect(lambda _checked=False, s=structure_set: self._save_structure_set_xyz(s))
            return
        index = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
        try:
            molecule = self.molecules[int(index)]
        except (IndexError, TypeError, ValueError):
            return
        remove_action = menu.addAction("この構造をセットから削除")
        remove_action.triggered.connect(lambda _checked=False, s=structure_set, m=molecule: self._remove_structure_set_member(s, m))

    def create_editable_copy_from_structure_set(self, source: StructureSet) -> StructureSet:
        clone = clone_as_editable_structure_set(source)
        self._add_editable_structure_set(clone, activate=True)
        self.statusBar().showMessage(f"{len(clone.molecules)} 構造の編集用コピーを作成しました", 4000)
        return clone

    def _add_loaded_molecule_to_structure_set(self, structure_set: StructureSet) -> None:
        candidates = [molecule for molecule in self.molecules if molecule not in structure_set.molecules]
        if not candidates:
            QtWidgets.QMessageBox.information(self, "構造を追加", "追加できる読み込み済み構造がありません。")
            return
        labels = [f"{index + 1}: {molecule.name or 'structure'}" for index, molecule in enumerate(candidates)]
        label, accepted = QtWidgets.QInputDialog.getItem(self, "構造を追加", "コピーする構造:", labels, 0, False)
        if not accepted:
            return
        selected = candidates[labels.index(label)]
        structure_set.molecules.append(clone_as_editable_molecule(selected))
        self._refresh_editable_structure_set_tree(structure_set)
        self.refresh_coordinate_text_if_visible(mark_dirty=True)

    def _add_file_molecules_to_structure_set(self, structure_set: StructureSet) -> None:
        path, _ = get_open_file_name(
            self, title="セットへ追加する構造を選択", file_filter="Structure files (*.xyz *.sdf *.mol *.pdb *.mol2);;All files (*.*)"
        )
        if not path:
            return
        try:
            from molecule_editor.core.document_io import documents_to_molecules, read_structure_documents

            added = [clone_as_editable_molecule(molecule) for molecule in documents_to_molecules(read_structure_documents(path))]
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "構造を追加", str(exc))
            return
        structure_set.molecules.extend(added)
        self._refresh_editable_structure_set_tree(structure_set)
        self.refresh_coordinate_text_if_visible(mark_dirty=True)

    def _remove_structure_set_member(self, structure_set: StructureSet, molecule: Molecule) -> None:
        if molecule not in structure_set.molecules:
            return
        if QtWidgets.QMessageBox.question(self, "構造を削除", "この構造を編集用セットから削除しますか？") != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        structure_set.molecules.remove(molecule)
        self._mol_tree_items.pop(id(molecule), None)
        if not structure_set.molecules:
            self._structure_set_registry().pop(structure_set.set_id, None)
            for index in range(self.tree.topLevelItemCount()):
                root = self.tree.topLevelItem(index)
                if root.data(0, STRUCTURE_SET_ROLE) == structure_set.set_id:
                    self.tree.takeTopLevelItem(index)
                    break
            return
        self._refresh_editable_structure_set_tree(structure_set)
        self.refresh_coordinate_text_if_visible(mark_dirty=True)

    def _save_structure_set_xyz(self, structure_set: StructureSet) -> None:
        path, _ = get_save_file_name(
            self, title="編集用セットを保存", suggested_name=structure_set.title, file_filter="XYZ (*.xyz);;All files (*.*)"
        )
        if not path:
            return
        from pathlib import Path

        destination = Path(path).with_suffix(".xyz") if not str(path).lower().endswith(".xyz") else Path(path)
        try:
            destination.write_text(structure_set.xyz_text, encoding="utf-8")
        except OSError as exc:
            QtWidgets.QMessageBox.warning(self, "編集用セットを保存", str(exc))
            return
        self.statusBar().showMessage(f"編集用セットを保存しました: {destination.name}", 4000)

    def _show_workflow_view_context_menu(self, target: QtWidgets.QWidget, pos: QtCore.QPoint) -> None:
        mol = getattr(getattr(self, "view", None), "molecule", None)
        if mol is None:
            return
        menu = self._build_workflow_context_menu_for_molecule(mol)
        if not menu.actions():
            return
        try:
            global_pos = target.mapToGlobal(pos)
        except Exception:
            global_pos = getattr(QtGui.QCursor, "pos", lambda: QtCore.QPoint())()
        menu.exec(global_pos)

    def _build_workflow_context_menu_for_molecule(self, mol: Molecule) -> QtWidgets.QMenu:
        menu = QtWidgets.QMenu(self)
        menu.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._add_workflow_context_actions_to_menu(menu, mol)
        return menu

    def _add_workflow_context_actions_to_menu(self, menu: QtWidgets.QMenu, mol: Molecule) -> None:
        actions = workflow_context_actions_for_molecule(mol)
        previous_group: str | None = None
        for descriptor in actions:
            if previous_group is not None and descriptor.group != previous_group:
                menu.addSeparator()
            previous_group = descriptor.group
            action = menu.addAction(descriptor.text)
            action.setEnabled(bool(descriptor.enabled))
            action.setProperty("workflow_context_action_id", descriptor.action_id)
            action.setProperty("workflow_context_group", descriptor.group)
            action.setProperty("workflow_state", descriptor.workflow.value)
            action.setProperty("direct_geometry_edit", descriptor.direct_geometry_edit)
            if descriptor.tooltip:
                action.setToolTip(descriptor.tooltip)
                action.setStatusTip(descriptor.tooltip)
            action.triggered.connect(
                lambda _checked=False, d=descriptor, m=mol: self._trigger_workflow_context_action(d, m)
            )

    def _menu_has_editable_copy_action(self, menu: QtWidgets.QMenu) -> bool:
        for action in menu.actions():
            if action.isSeparator():
                continue
            action_id = action.property("workflow_context_action_id") or action.property("settings_scope_action_id")
            if action_id is not None and canonical_workflow_action_id(str(action_id)) == EDITABLE_COPY_ACTION_ID:
                return True
        return False

    def _add_settings_scope_context_actions_to_menu(
        self,
        menu: QtWidgets.QMenu,
        molecules: Sequence[Molecule],
        *,
        include_editable_copy: bool = True,
    ) -> None:
        title = "選択構造" if len(molecules) > 1 else "この構造"
        editable_copy_action = None
        if include_editable_copy:
            editable_copy_action = menu.addAction(EDITABLE_COPY_ACTION_TEXT)
            editable_copy_action.setProperty("settings_scope_action_id", EDITABLE_COPY_ACTION_ID)
            editable_copy_action.setEnabled(len(molecules) == 1)
            menu.addSeparator()
        follow_action = menu.addAction(f"{title}を全体設定に追従")
        structure_action = menu.addAction(f"{title}を個別設定に切り替え")
        persistent_action = menu.addAction(f"{title}を起動時既定に戻す")
        menu.addSeparator()
        copy_runtime_action = menu.addAction(f"現在の全体設定を{title}にコピー")
        publish_action = menu.addAction(f"{title}の個別設定を全体設定へ反映")
        publish_action.setEnabled(len(molecules) == 1)

        if editable_copy_action is not None:
            editable_copy_action.triggered.connect(
                lambda _checked=False, m=molecules[0]: self.create_editable_copy_from_molecule(m, activate=True)
            )
        follow_action.triggered.connect(lambda _checked=False, ms=tuple(molecules): self.bulk_set_molecules_follow_runtime(ms))
        structure_action.triggered.connect(lambda _checked=False, ms=tuple(molecules): self.bulk_enable_structure_settings(ms))
        persistent_action.triggered.connect(lambda _checked=False, ms=tuple(molecules): self.bulk_reset_molecules_to_persistent_defaults(ms))
        copy_runtime_action.triggered.connect(lambda _checked=False, ms=tuple(molecules): self.bulk_copy_runtime_settings_to_molecules(ms))
        publish_action.triggered.connect(lambda _checked=False, m=molecules[0]: self.bulk_publish_molecule_settings_to_runtime(m))

    def _trigger_workflow_context_action(self, descriptor: WorkflowContextAction, mol: Molecule) -> None:
        action_id = canonical_workflow_action_id(descriptor.action_id)
        if action_id == EDITABLE_COPY_ACTION_ID:
            self.create_editable_copy_from_molecule(mol, activate=True)
            return
        if action_id in {"edit_atom"}:
            if hasattr(self, "edit_selected_atom_properties") and self.edit_selected_atom_properties():
                return
            self._trigger_named_action("edit_mode_action")
            return
        if action_id in {"edit_bond"}:
            if hasattr(self, "edit_selected_bond_properties") and self.edit_selected_bond_properties():
                return
            self._trigger_named_action("change_bond_action")
            return
        if action_id in {"edit_hydrogens"}:
            self._trigger_named_action("add_missing_hydrogens_action")
            return
        if action_id == "quick_clean":
            self._trigger_named_action("quick_clean_action")
            return
        if action_id in {"calculation_setup", "edit_calculation_settings", "create_corresponding_input"}:
            self._trigger_named_action("calculation_setup_action")
            return
        if action_id == "save_input":
            self._trigger_named_action("save_action")
            return
        if action_id == "show_result_summary":
            self._trigger_named_action("result_dashboard_action")
            return
        if action_id == "play_animation":
            self._trigger_named_action("trajectory_viewer_action")
            return
        if action_id == "show_packing":
            self._trigger_named_action("crystal_packing_display_action")
            return
        if action_id == "show_contacts":
            self.show_crystal_interaction_table()
            return
        if action_id == "cif_diagnostics":
            self.show_crystal_read_warnings()
            return
        self._show_workflow_context_status(descriptor.text)

    def _trigger_named_action(self, attr: str) -> None:
        action = getattr(self, attr, None)
        if action is not None and action.isEnabled():
            action.trigger()
            return
        self._show_workflow_context_status("この操作は現在の選択では使用できません。")

    def _show_workflow_context_status(self, text: str) -> None:
        try:
            self.statusBar().showMessage(str(text), 3000)
        except Exception:
            pass

    def _settings_scope_tree_molecules(self, item: QtWidgets.QTreeWidgetItem | None = None) -> list[Molecule]:
        tree = getattr(self, "tree", None)
        molecules = getattr(self, "molecules", [])
        items: list[QtWidgets.QTreeWidgetItem] = []
        if tree is not None:
            try:
                items.extend(tree.selectedItems())
            except Exception:
                pass
        if item is not None and item not in items:
            items.append(item)
        if not items and tree is not None:
            try:
                current = tree.currentItem()
                if current is not None:
                    items.append(current)
            except Exception:
                pass
        result: list[Molecule] = []
        seen: set[int] = set()
        for tree_item in items:
            try:
                idx = tree_item.data(0, QtCore.Qt.ItemDataRole.UserRole)
                if idx is None:
                    continue
                mol = molecules[int(idx)]
            except Exception:
                continue
            if id(mol) in seen:
                continue
            seen.add(id(mol))
            result.append(mol)
        return result

    def _settings_scope_sections_for_molecule(self, mol: Molecule) -> tuple[str, ...]:
        registry = getattr(self, "settings_registry", None)
        if registry is None:
            return ()
        sections: list[str] = []
        try:
            iterable = registry.iter_sections()
        except Exception:
            iterable = []
        for section in iterable:
            if not getattr(section, "supports_structure_override", True):
                continue
            try:
                if not section.is_enabled_for(mol):
                    continue
            except Exception:
                continue
            sections.append(str(section.key))
        return tuple(sections)

    def _settings_scope_categories_for_sections(self, section_keys: Iterable[str]) -> set[str]:
        registry = getattr(self, "settings_registry", None)
        if registry is None:
            return set()
        keys: list[str] = []
        for section_key in section_keys:
            try:
                keys.extend(registry.keys_for_section(section_key))
            except Exception:
                pass
        try:
            return invalidation_categories_for_settings(keys, registry)
        except Exception:
            return set()

    def _refresh_after_scope_bulk_operation(self, mol: Molecule, sections: Sequence[str]) -> None:
        active = getattr(getattr(self, "view", None), "molecule", None)
        categories = self._settings_scope_categories_for_sections(sections)
        if mol is not active:
            if categories:
                try:
                    mark_molecule_dirty(mol, categories)
                except Exception:
                    pass
            return

        section_set = set(sections)
        if "visual" in section_set and hasattr(self, "_apply_visual_settings_for_molecule"):
            try:
                self._apply_visual_settings_for_molecule(mol)
            except Exception:
                pass
        if "camera" in section_set and hasattr(self, "_sync_camera_projection_controls"):
            try:
                mode = self.settings_resolver.resolve("camera.projection_mode", mol)
                if getattr(self.view, "camera_projection_mode", None) != mode:
                    self.view.set_camera_projection_mode(mode, render=False)
                self._sync_camera_projection_controls()
            except Exception:
                pass
        if "crystal" in section_set and hasattr(self, "_apply_crystal_settings_for_molecule"):
            try:
                self._apply_crystal_settings_for_molecule(mol, refresh_view=True)
            except Exception:
                pass
        if "crystal_overlay" in section_set and hasattr(self, "_apply_crystal_overlay_settings_for_molecule"):
            try:
                self._apply_crystal_overlay_settings_for_molecule(mol)
            except Exception:
                pass
        if "analysis" in section_set and hasattr(self, "_sync_analysis_tool_area_controls_safe"):
            try:
                self._sync_analysis_tool_area_controls_safe()
            except Exception:
                pass
        try:
            (getattr(self, "_request_tool_area_update", self._update_tool_area))(getattr(self, "tree", None).currentItem() if getattr(self, "tree", None) is not None else None)
        except Exception:
            pass

    def _status_after_scope_bulk(self, message: str, count: int) -> None:
        try:
            self.statusBar().showMessage(f"{message}（{count} 件）", 3000)
        except Exception:
            pass

    def bulk_set_molecules_follow_runtime(self, molecules: Iterable[Molecule]) -> int:
        """Make selected structures follow runtime settings, preserving stored overrides."""
        writer = getattr(self, "settings_writer", None)
        if writer is None:
            return 0
        count = 0
        for mol in list(molecules):
            sections = self._settings_scope_sections_for_molecule(mol)
            if not sections:
                continue
            for section_key in sections:
                writer.disable_structure_override(mol, section_key)
            self._refresh_after_scope_bulk_operation(mol, sections)
            count += 1
        if count:
            self._status_after_scope_bulk("構造を全体設定に追従させました", count)
        return count

    def bulk_enable_structure_settings(self, molecules: Iterable[Molecule], *, preserve_existing: bool = True) -> int:
        """Enable per-structure settings for all applicable sections."""
        writer = getattr(self, "settings_writer", None)
        if writer is None:
            return 0
        count = 0
        for mol in list(molecules):
            sections = self._settings_scope_sections_for_molecule(mol)
            if not sections:
                continue
            for section_key in sections:
                writer.enable_structure_override_from_runtime(mol, section_key, preserve_existing=preserve_existing)
            self._refresh_after_scope_bulk_operation(mol, sections)
            count += 1
        if count:
            self._status_after_scope_bulk("構造を個別設定に切り替えました", count)
        return count

    def bulk_copy_runtime_settings_to_molecules(self, molecules: Iterable[Molecule]) -> int:
        """Copy current runtime values into structure overrides for selected molecules."""
        writer = getattr(self, "settings_writer", None)
        if writer is None:
            return 0
        count = 0
        for mol in list(molecules):
            sections = self._settings_scope_sections_for_molecule(mol)
            if not sections:
                continue
            for section_key in sections:
                writer.enable_structure_override_from_runtime(mol, section_key, preserve_existing=False)
            self._refresh_after_scope_bulk_operation(mol, sections)
            count += 1
        if count:
            self._status_after_scope_bulk("現在の全体設定を構造へコピーしました", count)
        return count

    def bulk_reset_molecules_to_persistent_defaults(self, molecules: Iterable[Molecule]) -> int:
        """Reset selected structures to startup defaults as structure-specific values."""
        writer = getattr(self, "settings_writer", None)
        if writer is None:
            return 0
        count = 0
        for mol in list(molecules):
            sections = self._settings_scope_sections_for_molecule(mol)
            if not sections:
                continue
            for section_key in sections:
                # Keep structure_settings entries rather than deleting them; the
                # explicit structure scope makes the reset independent from later
                # runtime edits while remaining reversible via follow-runtime.
                writer.reset_section_to_persistent(section_key, target=SettingsWriteTarget.STRUCTURE, molecule=mol)
                writer.set_section_scope(mol, section_key, SettingScope.STRUCTURE)
            self._refresh_after_scope_bulk_operation(mol, sections)
            count += 1
        if count:
            self._status_after_scope_bulk("構造を起動時既定値に戻しました", count)
        return count

    def bulk_publish_molecule_settings_to_runtime(self, molecule: Molecule) -> int:
        """Reflect one molecule's effective section settings to runtime settings."""
        writer = getattr(self, "settings_writer", None)
        resolver = getattr(self, "settings_resolver", None)
        if writer is None or resolver is None:
            return 0
        sections = self._settings_scope_sections_for_molecule(molecule)
        if not sections:
            return 0
        updated_keys: list[str] = []
        for section_key in sections:
            try:
                values = resolver.resolve_section(section_key, molecule)
                writer.write_section(section_key, values, target=SettingsWriteTarget.RUNTIME)
                updated_keys.extend(values.keys())
            except Exception:
                continue
        source_categories = self._settings_scope_categories_for_sections(sections)
        active = getattr(getattr(self, "view", None), "molecule", None)
        for mol in list(getattr(self, "molecules", [])):
            if mol is active or mol is molecule:
                continue
            try:
                profile = StructureSettingsProfile(mol, getattr(self, "settings_registry", None))
                # Runtime updates affect only sections that are following runtime;
                # a structure may override one section while following another.
                follower_sections = [
                    section for section in sections
                    if profile.get_section_scope(section) is not SettingScope.STRUCTURE
                ]
                categories = self._settings_scope_categories_for_sections(follower_sections)
                if categories:
                    mark_molecule_dirty(mol, categories)
            except Exception:
                pass
        if molecule is active:
            self._refresh_after_scope_bulk_operation(molecule, sections)
        else:
            # Publishing from a hidden molecule changes global runtime state; apply
            # it to the active follower if there is one, but do not regenerate the
            # hidden source molecule.
            if active is not None:
                try:
                    active_profile = StructureSettingsProfile(active, getattr(self, "settings_registry", None))
                    follower_sections = [section for section in sections if active_profile.get_section_scope(section) is not SettingScope.STRUCTURE]
                    if follower_sections:
                        self._refresh_after_scope_bulk_operation(active, follower_sections)
                except Exception:
                    pass
            if source_categories:
                try:
                    mark_molecule_dirty(molecule, source_categories)
                except Exception:
                    pass
        if updated_keys:
            self._status_after_scope_bulk("この構造の個別設定を全体設定へ反映しました", 1)
        return len(updated_keys)
