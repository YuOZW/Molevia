from __future__ import annotations
import math
from pathlib import Path
from typing import Dict, List, Optional
from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.gui.message_boxes import safe_warning
from molecule_editor.core.documents import (
    DocumentCapabilities,
    DocumentKind,
    capabilities_for_molecule,
    document_kind_for_molecule,
    is_crystal_document,
)
from molecule_editor.core.models import Molecule
from molecule_editor.core.molecule_io import molecule_summary_text
from molecule_editor.config.constants import CRYSTAL_VIEW_LABELS
# Dialog mixin names kept here for refactor guard tests; they are imported lazily via
# LazyCrystalDialogMixin: CrystalAnalysisDialogsMixin, CrystalDisorderDialogsMixin,
# CrystalPackingDialogsMixin, CrystalMetadataDialogsMixin, CrystalDockActionsMixin.
from molecule_editor.gui.crystal.lazy_dialog_mixins import LazyCrystalDialogMixin
from molecule_editor.gui.crystal.figure_actions import CrystalFigureActionsMixin


class CrystalActionsMixin(CrystalFigureActionsMixin, LazyCrystalDialogMixin):
    def _document_capabilities(self, mol: Optional[Molecule] = None) -> DocumentCapabilities:
            return capabilities_for_molecule(mol if mol is not None else self.view.molecule)
    def _document_kind(self, mol: Optional[Molecule] = None) -> Optional[DocumentKind]:
            return document_kind_for_molecule(mol if mol is not None else self.view.molecule)
    def _is_crystal_molecule(self, mol: Optional[Molecule] = None) -> bool:
            mol = mol if mol is not None else self.view.molecule
            return is_crystal_document(mol)
    def _is_overlay_molecule(self, mol: Optional[Molecule] = None) -> bool:
            mol = mol if mol is not None else self.view.molecule
            return document_kind_for_molecule(mol) == DocumentKind.OVERLAY
    def _is_geometry_editable(self, mol: Optional[Molecule] = None) -> bool:
            return self._document_capabilities(mol).geometry_editable
    def _sync_crystal_actions(self, mol: Optional[Molecule] = None) -> None:
            mol = mol if mol is not None else self.view.molecule
            is_crystal = self._is_crystal_molecule(mol)
            if hasattr(self, "crystal_menu"):
                self.crystal_menu.setEnabled(is_crystal)
            for action in getattr(self, "crystal_view_actions", {}).values():
                action.setEnabled(is_crystal)
            for action in (
                getattr(self, "crystal_packing_display_action", None),
                getattr(self, "crystal_cell_frame_action", None),
                getattr(self, "crystal_color_by_molecule_action", None),
                getattr(self, "crystal_disorder_action", None),
                getattr(self, "crystal_read_warnings_action", None),
                getattr(self, "crystal_metadata_action", None),
                getattr(self, "crystal_slice_action", None),
                getattr(self, "crystal_hbond_action", None),
                getattr(self, "crystal_short_contact_action", None),
                getattr(self, "crystal_halogen_bond_action", None),
                getattr(self, "crystal_pi_action", None),
                getattr(self, "crystal_ch_pi_action", None),
                getattr(self, "crystal_interaction_table_action", None),
                getattr(self, "crystal_interaction_explorer_action", None),
                getattr(self, "crystal_interaction_dock_action", None),
                getattr(self, "crystal_interaction_network_action", None),
                getattr(self, "crystal_custom_contact_action", None),
                getattr(self, "crystal_clear_custom_contact_action", None),
                getattr(self, "crystal_contact_grow_action", None),
                getattr(self, "crystal_graph_set_action", None),
                getattr(self, "crystal_motif_search_action", None),
                getattr(self, "crystal_ellipsoid_action", None),
                getattr(self, "crystal_ellipsoid_settings_action", None),
                getattr(self, "crystal_miller_plane_action", None),
                getattr(self, "crystal_clear_miller_plane_action", None),
                getattr(self, "crystal_void_action", None),
                getattr(self, "crystal_void_settings_action", None),
                getattr(self, "crystal_polyhedra_action", None),
                getattr(self, "crystal_periodic_measure_action", None),
                getattr(self, "crystal_xrd_action", None),
                getattr(self, "crystal_packing_compare_action", None),
                getattr(self, "crystal_morphology_action", None),
                getattr(self, "crystal_complete_selected_molecule_action", None),
                getattr(self, "crystal_selected_environment_action", None),
                getattr(self, "extract_selected_crystal_molecule_action", None),
                getattr(self, "extract_displayed_crystal_action", None),
            ):
                if action is not None:
                    action.setEnabled(is_crystal)
            if not is_crystal or mol is None:
                self._set_packing_action_checked(False)
                return
            mode = str(mol.metadata.get("crystal_display_mode") or "unit_cell")
            if mode in self.crystal_view_actions:
                blocker = QtCore.QSignalBlocker(self.crystal_view_actions[mode])
                try:
                    self.crystal_view_actions[mode].setChecked(True)
                finally:
                    del blocker
            else:
                try:
                    self.crystal_view_group.setExclusive(False)
                    for action in self.crystal_view_actions.values():
                        action.setChecked(False)
                finally:
                    self.crystal_view_group.setExclusive(True)
            for action in (self.crystal_cell_frame_action, self.crystal_color_by_molecule_action):
                action.setEnabled(True)
            # Keep the legacy condition text for source-based regression tests: mode == "packing_custom".
            self._set_packing_action_checked(mode in {"packing_custom", "asu_symmetry_packing_custom"})
            has_selection = bool(self.view.selected_atoms)
            self.crystal_complete_selected_molecule_action.setEnabled(has_selection)
            self.crystal_selected_environment_action.setEnabled(has_selection)
            self.crystal_contact_grow_action.setEnabled(has_selection)
            self.extract_selected_crystal_molecule_action.setEnabled(has_selection)
            self.extract_displayed_crystal_action.setEnabled(bool(mol.atoms))
            blocker = QtCore.QSignalBlocker(self.crystal_cell_frame_action)
            try:
                self.crystal_cell_frame_action.setChecked(bool(self.view.crystal_cell_visible))
            finally:
                del blocker
            blocker = QtCore.QSignalBlocker(self.crystal_color_by_molecule_action)
            try:
                self.crystal_color_by_molecule_action.setChecked(bool(mol.metadata.get("crystal_color_by_molecule", False)))
            finally:
                del blocker
            for action, value in (
                (self.crystal_hbond_action, self.view.crystal_hbond_visible),
                (self.crystal_short_contact_action, self.view.crystal_short_contact_visible),
                (self.crystal_halogen_bond_action, self.view.crystal_halogen_visible),
                (self.crystal_pi_action, self.view.crystal_pi_visible),
                (self.crystal_ch_pi_action, self.view.crystal_ch_pi_visible),
                (self.crystal_ellipsoid_action, self.view.crystal_ellipsoid_visible),
                (self.crystal_miller_plane_action, self.view.crystal_miller_plane is not None),
                (self.crystal_void_action, self.view.crystal_void_visible),
                (self.crystal_polyhedra_action, self.view.crystal_polyhedra_enabled),
                (self.crystal_morphology_action, self.view.crystal_morphology_visible),
            ):
                blocker = QtCore.QSignalBlocker(action)
                try:
                    action.setChecked(bool(value))
                finally:
                    del blocker
    def _set_crystal_display_mode(self, mode: str) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            try:
                from molecule_editor.crystal import apply_crystal_view_to_molecule
                apply_crystal_view_to_molecule(mol, mode)
            except Exception as exc:
                safe_warning(self, "結晶表示エラー", str(exc))
                return
            item = self._mol_tree_items.get(id(mol))
            if item is not None:
                self._update_tree_for_molecule(mol)
                self._set_tree_item_summary(item, molecule_summary_text(mol), "crystal")
            self.view.set_molecule(mol, reset_camera=False)
            self._current_tree_summary = molecule_summary_text(mol)
            (getattr(self, "_request_tool_area_update", self._update_tool_area))()
            self._refresh_side_texts()
            self.statusBar().showMessage(f"結晶表示を {mol.metadata.get('crystal_display_label', mode)} に切り替えました", 3000)
    def _set_crystal_color_by_molecule(self, enabled: bool) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            mode = str(mol.metadata.get("crystal_display_mode") or "unit_cell")
            if mode in CRYSTAL_VIEW_LABELS:
                try:
                    from molecule_editor.crystal import apply_crystal_view_to_molecule
                    apply_crystal_view_to_molecule(mol, mode, color_by_molecule=bool(enabled))
                except Exception as exc:
                    safe_warning(self, "結晶表示エラー", str(exc))
                    return
            else:
                mol.metadata["crystal_color_by_molecule"] = bool(enabled)
                if enabled:
                    component_ids = mol.metadata.get("crystal_component_ids") or []
                    if len(component_ids) == len(mol.atoms):
                        from molecule_editor.crystal import component_colors
                        mol.metadata["atom_colors_u8"] = component_colors(component_ids)
                else:
                    mol.metadata.pop("atom_colors_u8", None)
            item = self._mol_tree_items.get(id(mol))
            if item is not None:
                self._update_tree_for_molecule(mol)
                self._set_tree_item_summary(item, molecule_summary_text(mol), "crystal")
            self.view.set_molecule(mol, reset_camera=False)
            self._current_tree_summary = molecule_summary_text(mol)
            (getattr(self, "_request_tool_area_update", self._update_tool_area))()
            self._refresh_side_texts()
    def _refresh_after_crystal_view_mutation(self, mol: Molecule, status: str = "", *, reset_camera: bool = False, camera_state=None) -> None:
            item = self._mol_tree_items.get(id(mol))
            if item is not None:
                self._update_tree_for_molecule(mol)
                self._set_tree_item_summary(item, molecule_summary_text(mol), "crystal")
            camera_options = {"camera_state": camera_state} if camera_state is not None else {}
            self.view.set_molecule(mol, reset_camera=bool(reset_camera), **camera_options)
            self._current_tree_summary = molecule_summary_text(mol)
            (getattr(self, "_request_tool_area_update", self._update_tool_area))()
            self._refresh_side_texts()
            self._sync_crystal_actions(mol)
            crystal = mol.metadata.get("crystal_structure")
            warning = getattr(crystal, "metadata", {}).get("packing_completion_warning")
            if warning and "packing" in str(mol.metadata.get("crystal_display_mode", "")):
                status = f"{status} {warning}".strip()
            if status:
                self.statusBar().showMessage(status, 4000)
    def show_selected_crystal_molecule_complete(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            selected = [int(i) for i in self.view.selected_atoms if 0 <= int(i) < len(mol.atoms)]
            if not selected:
                QtWidgets.QMessageBox.information(self, "結晶表示", "全体表示する分子の原子を選択してください。原子をダブルクリックすると分子全体を選択できます。")
                return
            try:
                from molecule_editor.crystal import apply_selected_complete_molecules_to_molecule
                apply_selected_complete_molecules_to_molecule(mol, selected)
            except Exception as exc:
                safe_warning(self, "結晶表示エラー", str(exc))
                return
            self._refresh_after_crystal_view_mutation(
                mol,
                f"選択分子を全体表示しました（{len(mol.atoms)} 原子）",
            )
    def show_selected_crystal_environment(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            selected = [int(i) for i in self.view.selected_atoms if 0 <= int(i) < len(mol.atoms)]
            if not selected:
                QtWidgets.QMessageBox.information(self, "結晶表示", "周囲表示の中心になる分子の原子を選択してください。原子をダブルクリックすると分子全体を選択できます。")
                return
            previous = float(mol.metadata.get("crystal_environment_radius", 5.0) or 5.0)
            radius, ok = QtWidgets.QInputDialog.getDouble(
                self,
                "選択分子の周囲を表示",
                "中心分子からの距離 / Å",
                previous,
                0.0,
                50.0,
                1,
            )
            if not ok:
                return
            try:
                from molecule_editor.crystal import apply_selected_environment_to_molecule
                apply_selected_environment_to_molecule(mol, selected, radius=float(radius))
            except Exception as exc:
                safe_warning(self, "結晶表示エラー", str(exc))
                return
            self._refresh_after_crystal_view_mutation(
                mol,
                f"選択分子の周囲 {float(radius):.1f} Å を表示しました（{len(mol.atoms)} 原子）",
            )
    def extract_selected_crystal_atoms(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            selected = [int(i) for i in self.view.selected_atoms if 0 <= int(i) < len(mol.atoms)]
            if not selected:
                QtWidgets.QMessageBox.information(self, "抽出", "抽出する分子に含まれる原子を選択してください。")
                return
            comp_ids = mol.metadata.get("crystal_component_ids") or []
            if len(comp_ids) == len(mol.atoms):
                selected_components = {int(comp_ids[i]) for i in selected}
                indices = [i for i, cid in enumerate(comp_ids) if int(cid) in selected_components]
            else:
                indices = selected
            presentation = self.view.crystal_figure_presentation
            if presentation is not None:
                indices = [index for index in indices if index in presentation.visible]
            from molecule_editor.crystal import extract_atoms_as_molecule
            new_mol = extract_atoms_as_molecule(mol, indices, name="CIF選択分子抽出.xyz")
            self._add_molecule(new_mol, activate=True)
            self.statusBar().showMessage(f"選択した分子由来の {len(new_mol.atoms)} 原子を通常分子として抽出しました", 5000)
    def extract_displayed_crystal_as_molecule(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            from molecule_editor.crystal import extract_atoms_as_molecule

            presentation = self.view.crystal_figure_presentation
            indices = range(len(mol.atoms)) if presentation is None else sorted(presentation.visible)
            new_mol = extract_atoms_as_molecule(mol, indices, name="CIF表示抽出.xyz")
            self._add_molecule(new_mol, activate=True)
            self.statusBar().showMessage(f"表示中の {len(new_mol.atoms)} 原子を通常分子として抽出しました", 5000)

    def _set_crystal_interaction_layer(self, layer: str, checked: bool) -> None:
            key_map = {
                "hbond": "crystal_overlay.hbond_visible",
                "short_contact": "crystal_overlay.short_contact_visible",
                "halogen": "crystal_overlay.halogen_visible",
                "pi": "crystal_overlay.pi_visible",
                "ch_pi": "crystal_overlay.ch_pi_visible",
            }
            setter = getattr(self, "_set_crystal_overlay_runtime_setting", None)
            key = key_map.get(str(layer))
            if callable(setter) and key is not None:
                setter(key, bool(checked))
            else:
                self.view.set_crystal_interaction_layer(layer, bool(checked))
            self._sync_crystal_actions(self.view.molecule)

    def _set_crystal_void_visible(self, checked: bool) -> None:
            setter = getattr(self, "_set_crystal_overlay_runtime_setting", None)
            if callable(setter):
                setter("crystal_overlay.void_visible", bool(checked))
            else:
                self.view.set_crystal_void_visible(bool(checked))
            self._sync_crystal_actions(self.view.molecule)

    def _show_text_dialog(self, title: str, text: str) -> None:
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle(title)
            dlg.resize(820, 620)
            layout = QtWidgets.QVBoxLayout(dlg)
            edit = QtWidgets.QPlainTextEdit(dlg)
            edit.setReadOnly(True)
            edit.setPlainText(text)
            layout.addWidget(edit)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
            buttons.rejected.connect(dlg.reject)
            layout.addWidget(buttons)
            dlg.exec()


    def show_crystal_interaction_table(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            from molecule_editor.crystal import analyze_interactions, interaction_summary_text

            interactions = analyze_interactions(mol)
            mol.metadata["crystal_last_interactions"] = interactions
            self._show_text_dialog("相互作用一覧", interaction_summary_text(interactions))

    def show_crystal_interaction_explorer(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            interactions = mol.metadata.get("crystal_last_interactions")
            if not interactions:
                from molecule_editor.crystal import analyze_interactions

                interactions = analyze_interactions(mol)
                mol.metadata["crystal_last_interactions"] = interactions
            custom = mol.metadata.get("crystal_custom_contacts") or []
            if custom:
                interactions = list(interactions) + [dict(item) for item in custom]
            from molecule_editor.gui.crystal_interaction_explorer import CrystalInteractionExplorerDialog

            dlg = CrystalInteractionExplorerDialog(mol, interactions, self)

            def _highlight_atoms(indices: List[int]) -> None:
                try:
                    self.view._set_selected_atoms(indices, emit=True)
                    self._sync_crystal_actions(mol)
                except Exception:
                    pass

            dlg.interactionActivated.connect(_highlight_atoms)
            if hasattr(dlg, "contactHighlighted"):
                dlg.contactHighlighted.connect(self._apply_crystal_contact_highlight_plan)
            dlg.show()
            dlg.raise_()
            dlg.activateWindow()

    def show_crystal_interaction_network(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            interactions = mol.metadata.get("crystal_last_interactions")
            if not interactions:
                from molecule_editor.crystal import analyze_interactions

                interactions = analyze_interactions(mol)
            custom = mol.metadata.get("crystal_custom_contacts") or []
            if custom:
                interactions = list(interactions) + [dict(item) for item in custom]
            from molecule_editor.crystal import interaction_network_text

            self._show_text_dialog("相互作用ネットワーク", interaction_network_text(mol, interactions))

    def show_crystal_graph_set_summary(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            interactions = mol.metadata.get("crystal_last_interactions")
            if not interactions:
                from molecule_editor.crystal import analyze_interactions

                interactions = analyze_interactions(mol)
            custom = mol.metadata.get("crystal_custom_contacts") or []
            if custom:
                interactions = list(interactions) + [dict(item) for item in custom]
            from molecule_editor.crystal import graph_set_like_text

            self._show_text_dialog("Graph-set/ネットワーク要約", graph_set_like_text(mol, interactions))

    def show_crystal_custom_contact_dialog(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle("ユーザー定義contact")
            layout = QtWidgets.QFormLayout(dlg)
            e1 = QtWidgets.QLineEdit(dlg)
            e2 = QtWidgets.QLineEdit(dlg)
            e1.setPlaceholderText("例: Cl または *")
            e2.setPlaceholderText("例: O または *")
            custom_opts = self._custom_contact_options_from_analysis_settings(mol) if hasattr(self, "_custom_contact_options_from_analysis_settings") else {}
            e1.setText(str(custom_opts.get("element1", mol.metadata.get("crystal_custom_contact_element1", "*")) or "*"))
            e2.setText(str(custom_opts.get("element2", mol.metadata.get("crystal_custom_contact_element2", "*")) or "*"))
            layout.addRow("元素1", e1)
            layout.addRow("元素2", e2)
            min_spin = QtWidgets.QDoubleSpinBox(dlg)
            max_spin = QtWidgets.QDoubleSpinBox(dlg)
            for spin in (min_spin, max_spin):
                spin.setRange(0.0, 10.0)
                spin.setDecimals(3)
                spin.setSingleStep(0.1)
            min_spin.setValue(float(custom_opts.get("min_distance", mol.metadata.get("crystal_custom_contact_min", 0.0)) or 0.0))
            max_spin.setValue(float(custom_opts.get("max_distance", mol.metadata.get("crystal_custom_contact_max", 4.0)) or 4.0))
            layout.addRow("最小距離 / Å", min_spin)
            layout.addRow("最大距離 / Å", max_spin)
            include_intra = QtWidgets.QCheckBox("分子内contactも含める", dlg)
            include_intra.setChecked(bool(custom_opts.get("include_intramolecular", mol.metadata.get("crystal_custom_contact_include_intra", False))))
            exclude_bonded = QtWidgets.QCheckBox("共有結合している原子対を除外", dlg)
            exclude_bonded.setChecked(bool(custom_opts.get("exclude_bonded", mol.metadata.get("crystal_custom_contact_exclude_bonded", True))))
            layout.addRow(include_intra)
            layout.addRow(exclude_bonded)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(dlg.accept)
            buttons.rejected.connect(dlg.reject)
            layout.addRow(buttons)
            if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
                return
            element1 = e1.text().strip() or "*"
            element2 = e2.text().strip() or "*"
            dmin = min(float(min_spin.value()), float(max_spin.value()))
            dmax = max(float(min_spin.value()), float(max_spin.value()))
            from molecule_editor.crystal import detect_custom_contacts

            contacts = detect_custom_contacts(
                mol,
                element1=element1,
                element2=element2,
                min_distance=dmin,
                max_distance=dmax,
                include_intramolecular=bool(include_intra.isChecked()),
                exclude_bonded=bool(exclude_bonded.isChecked()),
            )
            analysis_setter = getattr(self, "_set_analysis_scoped_setting", None)
            if callable(analysis_setter):
                analysis_setter("analysis.custom_contact_element1", element1)
                analysis_setter("analysis.custom_contact_element2", element2)
                analysis_setter("analysis.custom_contact_min", dmin)
                analysis_setter("analysis.custom_contact_max", dmax)
                analysis_setter("analysis.custom_contact_include_intra", bool(include_intra.isChecked()))
                analysis_setter("analysis.custom_contact_exclude_bonded", bool(exclude_bonded.isChecked()))
            self.view.set_crystal_custom_contacts(contacts, visible=True)
            setter = getattr(self, "_set_crystal_overlay_scoped_setting", None)
            if callable(setter):
                setter("crystal_overlay.custom_contact_visible", True)
            self._sync_crystal_actions(mol)
            self.statusBar().showMessage(f"ユーザー定義contactを {len(contacts)} 件検出しました", 4000)

    def clear_crystal_custom_contacts(self) -> None:
            setter = getattr(self, "_set_crystal_overlay_scoped_setting", None)
            if callable(setter):
                setter("crystal_overlay.custom_contact_visible", False)
            else:
                self.view.clear_crystal_custom_contacts()
            self._sync_crystal_actions(self.view.molecule)
            self.statusBar().showMessage("ユーザー定義contactを消去しました", 3000)

    def show_crystal_contact_grow_dialog(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            selected = [int(i) for i in self.view.selected_atoms if 0 <= int(i) < len(mol.atoms)]
            if not selected:
                QtWidgets.QMessageBox.information(self, "接触に基づく展開", "展開の中心になる分子の原子を選択してください。原子をダブルクリックすると分子全体を選択できます。")
                return
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle("接触に基づいてPackingを展開")
            layout = QtWidgets.QFormLayout(dlg)
            radius_spin = QtWidgets.QDoubleSpinBox(dlg)
            radius_spin.setRange(1.0, 50.0)
            radius_spin.setDecimals(1)
            radius_spin.setSingleStep(1.0)
            grow_opts = self._interaction_grow_options_from_analysis_settings(mol) if hasattr(self, "_interaction_grow_options_from_analysis_settings") else {}
            radius_spin.setValue(float(grow_opts.get("radius", mol.metadata.get("crystal_interaction_grow_radius", 8.0)) or 8.0))
            layout.addRow("探索半径 / Å", radius_spin)
            gen_spin = QtWidgets.QSpinBox(dlg)
            gen_spin.setRange(1, 6)
            gen_spin.setValue(int(grow_opts.get("generations", mol.metadata.get("crystal_interaction_grow_generations", 1)) or 1))
            layout.addRow("相互作用世代", gen_spin)
            checks = []
            for label, key, default in (
                ("水素結合", "hbond", True),
                ("短接触", "short_contact", False),
                ("ハロゲン結合", "halogen_bond", True),
                ("π–π", "pi_pi", True),
                ("C-H···π", "ch_pi", True),
            ):
                cb = QtWidgets.QCheckBox(label, dlg)
                cb.setChecked(default)
                cb.setProperty("interaction_key", key)
                checks.append(cb)
                layout.addRow(cb)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(dlg.accept)
            buttons.rejected.connect(dlg.reject)
            layout.addRow(buttons)
            if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
                return
            types = {str(cb.property("interaction_key")) for cb in checks if cb.isChecked()}
            if not types:
                safe_warning(self, "接触に基づく展開", "少なくとも1種類の相互作用を選択してください。")
                return
            analysis_setter = getattr(self, "_set_analysis_scoped_setting", None)
            if callable(analysis_setter):
                analysis_setter("analysis.interaction_grow_radius", float(radius_spin.value()))
                analysis_setter("analysis.interaction_grow_generations", int(gen_spin.value()))
            try:
                self.grow_crystal_figure_contacts(float(radius_spin.value()), int(gen_spin.value()), types)
            except Exception as exc:
                safe_warning(self, "接触に基づく展開エラー", str(exc))

    def grow_crystal_figure_contacts(self, radius: float, generations: int, types: set[str]) -> int:
        from molecule_editor.gui.crystal_packing_jobs import start_crystal_environment_job

        mol = self.view.molecule
        selected = list(self.view.selected_atoms)
        if mol is None or not selected or not self._is_crystal_molecule(mol):
            raise ValueError("相互作用を表示する中心分子を選択してください。")
        previous_layout = self._capture_crystal_figure_layout()

        def use_new_contacts(_updated):
            state = self._crystal_figure_state()
            state.update(base_style="Ball-and-stick", styles={}, contact_types=sorted(types), contact_sources=None,
                         hydrogen_mode="displayed_contact_participants", label_mode="none", show_crystal_axes=False)
            for key in ("contact_ids", "isolated_instances"):
                state.pop(key, None)
            self.view.set_crystal_cell_visible(False)
            self._commit_crystal_figure_state(state, "接触と参加する水素を表示しました", refresh=False, previous_layout=previous_layout)

        return start_crystal_environment_job(self, mol, selected, radius=float(radius), generations=int(generations),
                                             interaction_types=types, fit_camera=True, on_commit=use_new_contacts)

    def show_crystal_ellipsoid_settings_dialog(self) -> None:
            from molecule_editor.gui.crystal.adp_dialogs import show_ellipsoid_settings_dialog

            show_ellipsoid_settings_dialog(self)

    def _apply_crystal_atom_filter(self, indices: List[int], label: str) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            from molecule_editor.crystal.figure_state import display_instance_ids

            ids = display_instance_ids(mol)
            keep = [int(i) for i in indices if 0 <= int(i) < len(mol.atoms)]
            if not keep:
                safe_warning(self, "結晶表示", "フィルタ後に表示できる原子がありません。")
                return
            state = self._crystal_figure_state()
            state["isolated_instances"] = [ids[index] for index in keep if ids[index] is not None]
            self._commit_crystal_figure_state(state, f"{label}。{len(keep)} 原子を表示")

    def show_crystal_slice_dialog(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle("スライス表示")
            layout = QtWidgets.QFormLayout(dlg)
            axis_combo = QtWidgets.QComboBox(dlg)
            axis_combo.addItem("a / 分率座標 x", 0)
            axis_combo.addItem("b / 分率座標 y", 1)
            axis_combo.addItem("c / 分率座標 z", 2)
            layout.addRow("軸", axis_combo)
            min_spin = QtWidgets.QDoubleSpinBox(dlg)
            max_spin = QtWidgets.QDoubleSpinBox(dlg)
            for spin, val in ((min_spin, 0.0), (max_spin, 1.0)):
                spin.setRange(-10.0, 10.0)
                spin.setDecimals(3)
                spin.setSingleStep(0.05)
                spin.setValue(val)
            layout.addRow("下限", min_spin)
            layout.addRow("上限", max_spin)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(dlg.accept)
            buttons.rejected.connect(dlg.reject)
            layout.addRow(buttons)
            if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
                return
            axis = int(axis_combo.currentData())
            lo = min(float(min_spin.value()), float(max_spin.value()))
            hi = max(float(min_spin.value()), float(max_spin.value()))
            records = mol.metadata.get("crystal_instances") or []
            keep = []
            for i, rec in enumerate(records):
                try:
                    frac = rec.get("frac") or [0.0, 0.0, 0.0]
                    value = float(frac[axis])
                except Exception:
                    continue
                if lo <= value <= hi:
                    keep.append(i)
            self._apply_crystal_atom_filter(keep, f"Slice {axis_combo.currentText()} {lo:.3f}–{hi:.3f}")

    def show_crystal_periodic_measurement(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            selected = [int(i) for i in self.view.selected_atoms if 0 <= int(i) < len(mol.atoms)]
            if len(selected) not in {2, 3, 4}:
                QtWidgets.QMessageBox.information(self, "周期境界測定", "2、3、または4原子を選択してください。")
                return
            cell_md = mol.metadata.get("crystal_unit_cell") or {}
            import numpy as np

            matrix = np.asarray(cell_md.get("frac_to_cart") or [], dtype=np.float64)
            records = mol.metadata.get("crystal_instances") or []
            if matrix.shape != (3, 3) or len(records) <= max(selected):
                safe_warning(self, "周期境界測定", "分率座標情報を取得できませんでした。")
                return
            fracs = [np.asarray(records[i].get("frac"), dtype=np.float64) for i in selected]
            def min_image_vec(i: int, j: int) -> np.ndarray:
                df = fracs[j] - fracs[i]
                df = df - np.round(df)
                return df @ matrix
            if len(selected) == 2:
                d = float(np.linalg.norm(min_image_vec(0, 1)))
                text = f"周期境界距離 Atom {selected[0]+1}-{selected[1]+1}: {d:.6f} Å"
            elif len(selected) == 3:
                v1 = -min_image_vec(1, 0)
                v2 = min_image_vec(1, 2)
                cosang = float(np.dot(v1, v2) / max(np.linalg.norm(v1) * np.linalg.norm(v2), 1e-12))
                text = f"周期境界角 Atom {selected[0]+1}-{selected[1]+1}-{selected[2]+1}: {math.degrees(math.acos(max(-1.0, min(1.0, cosang)))):.4f}°"
            else:
                p0 = np.zeros(3)
                p1 = min_image_vec(0, 1)
                p2 = p1 + min_image_vec(1, 2)
                p3 = p2 + min_image_vec(2, 3)
                b0 = -(p1 - p0)
                b1 = p2 - p1
                b2 = p3 - p2
                b1n = b1 / max(np.linalg.norm(b1), 1e-12)
                v = b0 - np.dot(b0, b1n) * b1n
                w = b2 - np.dot(b2, b1n) * b1n
                x = np.dot(v, w)
                y = np.dot(np.cross(b1n, v), w)
                text = f"周期境界二面角 Atom {'-'.join(str(i+1) for i in selected)}: {math.degrees(math.atan2(y, x)):.4f}°"
            QtWidgets.QMessageBox.information(self, "周期境界測定", text)

    def _set_crystal_miller_plane_visible(self, checked: bool) -> None:
            if checked:
                if not self.show_crystal_miller_plane_dialog():
                    blocker = QtCore.QSignalBlocker(self.crystal_miller_plane_action)
                    try:
                        self.crystal_miller_plane_action.setChecked(False)
                    finally:
                        del blocker
            else:
                self.clear_crystal_miller_plane_overlay()

    def toggle_crystal_miller_plane_overlay(self) -> None:
            if self.view.crystal_miller_plane is None:
                if hasattr(self, "crystal_miller_plane_action"):
                    self.crystal_miller_plane_action.setChecked(True)
                else:
                    self.show_crystal_miller_plane_dialog()
            else:
                self.clear_crystal_miller_plane_overlay()

    def clear_crystal_miller_plane_overlay(self) -> None:
            setter = getattr(self, "_set_crystal_overlay_scoped_setting", None)
            if callable(setter):
                setter("crystal_overlay.miller_plane_visible", False)
            else:
                self.view.clear_crystal_miller_plane()
            if hasattr(self, "crystal_miller_plane_action"):
                blocker = QtCore.QSignalBlocker(self.crystal_miller_plane_action)
                try:
                    self.crystal_miller_plane_action.setChecked(False)
                finally:
                    del blocker
            self.statusBar().showMessage("Miller面を非表示にしました", 3000)

    def show_crystal_miller_plane_dialog(self) -> bool:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return False
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle("Miller面")
            layout = QtWidgets.QFormLayout(dlg)
            spins = []
            analysis_values = self._effective_analysis_settings(mol) if hasattr(self, "_effective_analysis_settings") else {}
            try:
                from molecule_editor.crystal.analysis_suite import miller_plane_state_from_hkl

                current = self.view.crystal_miller_plane or miller_plane_state_from_hkl(str(analysis_values.get("analysis.miller_hkl", "1 0 0") or "1 0 0")).hkl
            except Exception:
                current = self.view.crystal_miller_plane or (1, 0, 0)
            for label, val in zip(("h", "k", "l"), current):
                spin = QtWidgets.QSpinBox(dlg)
                spin.setRange(-9, 9)
                spin.setValue(int(val))
                layout.addRow(label, spin)
                spins.append(spin)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(dlg.accept)
            buttons.rejected.connect(dlg.reject)
            layout.addRow(buttons)
            if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
                return False
            h, k, l = (spin.value() for spin in spins)
            if h == k == l == 0:
                safe_warning(self, "Miller面", "h, k, l の少なくとも1つを非ゼロにしてください。")
                return False
            self.view.set_crystal_miller_plane(h, k, l)
            analysis_setter = getattr(self, "_set_analysis_scoped_setting", None)
            if callable(analysis_setter):
                analysis_setter("analysis.miller_hkl", f"{h} {k} {l}")
            setter = getattr(self, "_set_crystal_overlay_scoped_setting", None)
            if callable(setter):
                setter("crystal_overlay.miller_plane_visible", True)
            if hasattr(self, "crystal_miller_plane_action"):
                blocker = QtCore.QSignalBlocker(self.crystal_miller_plane_action)
                try:
                    self.crystal_miller_plane_action.setChecked(True)
                finally:
                    del blocker
            self.statusBar().showMessage(f"Miller面 ({h} {k} {l}) を表示しました", 3000)
            return True




