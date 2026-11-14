from __future__ import annotations

from typing import List, Optional

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.core.documents import DocumentKind, document_kind_for_molecule
from molecule_editor.core.models import Molecule
from molecule_editor.core.molecule_io import molecule_summary_text


class OverlayActionsMixin:
    def _sync_overlay_actions(self, mol: Optional[Molecule] = None) -> None:
            mol = mol if mol is not None else self.view.molecule
            has_two_structures = sum(1 for m in self.molecules if m.atoms) >= 2
            is_overlay = self._is_overlay_molecule(mol)
            for action_name, enabled in (
                ("overlay_structures_action", has_two_structures),
                ("multi_structure_scene_action", has_two_structures),
                ("manual_overlay_action", has_two_structures),
                ("overlay_manager_action", is_overlay),
                ("overlay_report_action", is_overlay),
                ("overlay_difference_vectors_action", is_overlay),
                ("extract_overlay_as_molecule_action", is_overlay),
            ):
                action = getattr(self, action_name, None)
                if action is not None:
                    action.setEnabled(bool(enabled))
            if not is_overlay and hasattr(self, "overlay_difference_vectors_action"):
                blocker = QtCore.QSignalBlocker(self.overlay_difference_vectors_action)
                try:
                    self.overlay_difference_vectors_action.setChecked(False)
                finally:
                    del blocker

    def _overlay_candidate_molecules(self, *, exclude_current: bool = False) -> List[Molecule]:
            current = self.view.molecule
            out: List[Molecule] = []
            for mol in self.molecules:
                if exclude_current and mol is current:
                    continue
                if not mol.atoms:
                    continue
                # Existing overlay documents can be compared too, but by default they
                # make confusing sources because their atoms are already combined.
                if document_kind_for_molecule(mol) == DocumentKind.OVERLAY:
                    continue
                out.append(mol)
            return out

    def _refresh_overlay_after_mutation(self, mol: Molecule, message: str = "") -> None:
            from molecule_editor.core.overlay import rebuild_overlay_molecule

            rebuild_overlay_molecule(mol)
            item = self._mol_tree_items.get(id(mol))
            if item is not None:
                self._update_tree_for_molecule(mol)
                self._set_tree_item_summary(item, molecule_summary_text(mol), "overlay")
            self.view.set_molecule(mol, reset_camera=False)
            self._current_tree_summary = molecule_summary_text(mol)
            self._refresh_side_texts()
            (getattr(self, "_request_tool_area_update", self._update_tool_area))()
            self._sync_overlay_actions(mol)
            if message:
                self.statusBar().showMessage(message, 4000)

    def show_structure_overlay_dialog(self) -> None:
            ref = self.view.molecule
            if ref is None or not ref.atoms:
                return
            candidates = [(i, m) for i, m in enumerate(self.molecules) if m is not ref and m.atoms and document_kind_for_molecule(m) != DocumentKind.OVERLAY]
            if not candidates:
                QtWidgets.QMessageBox.information(self, "重ね合わせ", "重ね合わせ対象になる別構造が読み込まれていません。")
                return
            labels = [f"{i + 1}: {m.name} ({len(m.atoms)} atoms)" for i, m in candidates]
            label, ok = QtWidgets.QInputDialog.getItem(self, "複数構造の重ね合わせ", "重ね合わせる構造", labels, 0, False)
            if not ok or not label:
                return
            idx = labels.index(label)
            mobile = candidates[idx][1]
            try:
                from molecule_editor.core.overlay import create_overlay_molecule

                overlay, results = create_overlay_molecule([ref, mobile], align_to_first=True)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, "重ね合わせエラー", str(exc))
                return
            self._add_molecule(overlay, activate=True)
            rmsd = results[0].get("rmsd") if results else None
            if rmsd is not None:
                self.statusBar().showMessage(f"重ね合わせ構造を作成しました（RMSD={float(rmsd):.4f} Å）", 5000)
            else:
                self.statusBar().showMessage("重ね合わせ構造を作成しました", 5000)

    def show_multi_structure_scene_dialog(self) -> None:
            candidates = self._overlay_candidate_molecules(exclude_current=False)
            if len(candidates) < 2:
                QtWidgets.QMessageBox.information(self, "複数構造表示", "2個以上の構造を読み込んでください。")
                return
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle("複数構造を同時表示")
            dlg.resize(520, 460)
            layout = QtWidgets.QVBoxLayout(dlg)
            layout.addWidget(QtWidgets.QLabel("同時表示する構造を選択してください。先頭の選択構造を重ね合わせの参照にします。"))
            list_widget = QtWidgets.QListWidget(dlg)
            list_widget.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.MultiSelection)
            for i, mol in enumerate(candidates):
                item = QtWidgets.QListWidgetItem(f"{i + 1}: {mol.name} ({len(mol.atoms)} atoms)")
                item.setData(QtCore.Qt.UserRole, i)
                item.setSelected(mol is self.view.molecule or i < 2)
                list_widget.addItem(item)
            layout.addWidget(list_widget, 1)
            align_box = QtWidgets.QCheckBox("2番目以降を先頭構造に自動重ね合わせする")
            align_box.setChecked(False)
            layout.addWidget(align_box)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(dlg.accept)
            buttons.rejected.connect(dlg.reject)
            layout.addWidget(buttons)
            if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
                return
            selected: List[Molecule] = []
            for row in range(list_widget.count()):
                item = list_widget.item(row)
                if item.isSelected():
                    selected.append(candidates[int(item.data(QtCore.Qt.UserRole))])
            if len(selected) < 2:
                QtWidgets.QMessageBox.warning(self, "複数構造表示", "2個以上の構造を選択してください。")
                return
            try:
                from molecule_editor.core.overlay import create_overlay_molecule

                overlay, results = create_overlay_molecule(selected, align_to_first=align_box.isChecked())
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, "複数構造表示エラー", str(exc))
                return
            self._add_molecule(overlay, activate=True)
            self.statusBar().showMessage(f"{len(selected)}構造の同時表示を作成しました", 5000)

    def show_manual_overlay_dialog(self) -> None:
            ref = self.view.molecule
            if ref is None or not ref.atoms:
                return
            candidates = [
                m
                for m in self.molecules
                if m is not ref and m.atoms and document_kind_for_molecule(m) != DocumentKind.OVERLAY
            ]
            if not candidates:
                QtWidgets.QMessageBox.information(self, "対応原子重ね合わせ", "重ね合わせ対象になる別構造が読み込まれていません。")
                return

            existing = getattr(self, "_manual_overlay_dialog", None)
            if existing is not None:
                try:
                    existing.raise_()
                    existing.activateWindow()
                    return
                except Exception:
                    self._manual_overlay_dialog = None

            original_molecule = ref
            original_selection = list(getattr(self.view, "selected_atoms", []) or [])
            original_camera = None
            if hasattr(self.view, "camera_state"):
                try:
                    original_camera = self.view.camera_state()
                except Exception:
                    original_camera = None

            def show_source(mol: Molecule, selection: List[int]) -> None:
                self._display_molecule_from_tree(mol, reset_camera=True)
                if selection and hasattr(self.view, "_set_selected_atoms"):
                    self.view._set_selected_atoms(selection, emit=True)

            def current_selection() -> list[int]:
                return list(getattr(self.view, "selected_atoms", []) or [])

            restored = {"done": False}

            def restore_original_view() -> None:
                if restored["done"]:
                    return
                restored["done"] = True
                if original_molecule is None:
                    return
                self._display_molecule_from_tree(original_molecule, reset_camera=False)
                if original_camera is not None and hasattr(self.view, "restore_camera_state"):
                    try:
                        self.view.restore_camera_state(original_camera, render=False)
                    except Exception:
                        pass
                if hasattr(self.view, "_set_selected_atoms"):
                    self.view._set_selected_atoms(original_selection, emit=True)
                elif hasattr(self.view, "selected_atoms"):
                    self.view.selected_atoms = list(original_selection)
                if hasattr(self.view, "_render"):
                    try:
                        self.view._render()
                    except Exception:
                        pass

            def create_manual_overlay(reference: Molecule, mobile: Molecule, ref_ids: list[int], mob_ids: list[int]) -> bool:
                try:
                    from molecule_editor.core.overlay import create_overlay_molecule

                    overlay, results = create_overlay_molecule(
                        [reference, mobile],
                        align_to_first=True,
                        manual_pair=(ref_ids, mob_ids),
                    )
                except Exception as exc:
                    QtWidgets.QMessageBox.warning(self, "対応原子重ね合わせエラー", str(exc))
                    return False
                restored["done"] = True
                self._add_molecule(overlay, activate=True)
                rmsd = results[0].get("rmsd") if results else None
                if rmsd is not None:
                    self.statusBar().showMessage(
                        f"対応原子重ね合わせを作成しました（{len(ref_ids)}原子, RMSD={float(rmsd):.4f} Å）",
                        5000,
                    )
                else:
                    self.statusBar().showMessage("対応原子重ね合わせを作成しました", 5000)
                return True

            from molecule_editor.gui.overlay_correspondence_dialog import OverlayCorrespondenceDialog

            dlg = OverlayCorrespondenceDialog(
                self,
                reference=ref,
                mobile_candidates=candidates,
                show_source=show_source,
                current_selection=current_selection,
                create_overlay=create_manual_overlay,
                restore_original_view=restore_original_view,
            )
            self._manual_overlay_dialog = dlg

            def clear_dialog_ref(*_args: object) -> None:
                if getattr(self, "_manual_overlay_dialog", None) is dlg:
                    self._manual_overlay_dialog = None

            dlg.finished.connect(clear_dialog_ref)
            dlg.destroyed.connect(clear_dialog_ref)
            dlg.show()

    def show_overlay_manager_dialog(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_overlay_molecule(mol):
                return
            layers = mol.metadata.get("overlay_layers") or []
            if not layers:
                QtWidgets.QMessageBox.information(self, "重ね合わせマネージャ", "重ね合わせレイヤーがありません。")
                return
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle("重ね合わせマネージャ")
            dlg.resize(820, 380)
            layout = QtWidgets.QVBoxLayout(dlg)
            table = QtWidgets.QTableWidget(len(layers), 8, dlg)
            table.setHorizontalHeaderLabels(["表示", "構造", "原子", "色", "不透明度", "Tx", "Ty", "Tz"])
            table.horizontalHeader().setStretchLastSection(True)
            controls = []
            for row, layer in enumerate(layers):
                visible = QtWidgets.QCheckBox()
                visible.setChecked(bool(layer.get("visible", True)))
                name_item = QtWidgets.QTableWidgetItem(str(layer.get("name", f"structure {row + 1}")))
                name_item.setFlags(name_item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
                atom_item = QtWidgets.QTableWidgetItem(str(layer.get("atom_count", len(layer.get("atoms") or []))))
                atom_item.setFlags(atom_item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
                color_button = QtWidgets.QPushButton()
                color = [int(c) for c in (layer.get("color") or [128, 128, 128])[:3]]
                color_button.setText(f"#{color[0]:02X}{color[1]:02X}{color[2]:02X}")
                color_button.setStyleSheet(f"background-color: rgb({color[0]}, {color[1]}, {color[2]});")
                opacity = QtWidgets.QDoubleSpinBox()
                opacity.setRange(0.05, 1.0)
                opacity.setSingleStep(0.05)
                opacity.setDecimals(2)
                opacity.setValue(float(layer.get("opacity", 1.0)))
                trans = layer.get("translation") or [0.0, 0.0, 0.0]
                spins = []
                for axis in range(3):
                    spin = QtWidgets.QDoubleSpinBox()
                    spin.setRange(-10000.0, 10000.0)
                    spin.setDecimals(4)
                    spin.setSingleStep(0.1)
                    spin.setValue(float(trans[axis] if axis < len(trans) else 0.0))
                    spins.append(spin)
                state = {"color": color}
                def choose_color(st=state, btn=color_button):
                    qcol = QtWidgets.QColorDialog.getColor(QtGui.QColor(st["color"][0], st["color"][1], st["color"][2]), dlg, "レイヤー色")
                    if qcol.isValid():
                        st["color"] = [qcol.red(), qcol.green(), qcol.blue()]
                        btn.setText(f"#{qcol.red():02X}{qcol.green():02X}{qcol.blue():02X}")
                        btn.setStyleSheet(f"background-color: rgb({qcol.red()}, {qcol.green()}, {qcol.blue()});")
                color_button.clicked.connect(choose_color)
                table.setCellWidget(row, 0, visible)
                table.setItem(row, 1, name_item)
                table.setItem(row, 2, atom_item)
                table.setCellWidget(row, 3, color_button)
                table.setCellWidget(row, 4, opacity)
                for axis, spin in enumerate(spins):
                    table.setCellWidget(row, 5 + axis, spin)
                controls.append((visible, state, opacity, spins))
            layout.addWidget(table)
            note = QtWidgets.QLabel("不透明度は現在の単一分子レンダリング経路では白背景への色ブレンドとして表現します。")
            note.setWordWrap(True)
            layout.addWidget(note)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Apply | QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
            layout.addWidget(buttons)
            def apply_changes() -> None:
                for row, (visible, state, opacity, spins) in enumerate(controls):
                    layers[row]["visible"] = bool(visible.isChecked())
                    layers[row]["color"] = list(state["color"])
                    layers[row]["opacity"] = float(opacity.value())
                    layers[row]["translation"] = [float(spin.value()) for spin in spins]
                self._refresh_overlay_after_mutation(mol, "重ね合わせレイヤー設定を更新しました")
            buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Apply).clicked.connect(apply_changes)
            buttons.accepted.connect(lambda: (apply_changes(), dlg.accept()))
            buttons.rejected.connect(dlg.reject)
            dlg.exec()

    def show_overlay_report_dialog(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_overlay_molecule(mol):
                return
            from molecule_editor.core.overlay import overlay_rmsd_table

            self._show_text_dialog("RMSD/差分レポート", overlay_rmsd_table(mol))

    def toggle_overlay_difference_vectors(self, checked: bool) -> None:
            mol = self.view.molecule
            is_overlay = mol is not None and self._is_overlay_molecule(mol)
            if hasattr(self, "overlay_difference_vectors_action") and self.overlay_difference_vectors_action.isChecked() != bool(checked):
                blocker = QtCore.QSignalBlocker(self.overlay_difference_vectors_action)
                try:
                    self.overlay_difference_vectors_action.setChecked(bool(checked))
                finally:
                    del blocker
            if not checked or not is_overlay:
                self.view.clear_force_arrows()
                return
            from molecule_editor.core.overlay import overlay_force_vectors_for_display

            vectors = overlay_force_vectors_for_display(mol)
            if not vectors or all(abs(x) + abs(y) + abs(z) < 1.0e-12 for x, y, z in vectors):
                QtWidgets.QMessageBox.information(self, "差分ベクトル", "表示できる差分ベクトルがありません。")
                self.view.clear_force_arrows()
                return
            self.view.set_force_arrows(vectors, visible=True, scale_mode="normalized", absolute_scale=1.0, max_length=2.5)

    def extract_overlay_as_molecule(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_overlay_molecule(mol):
                return
            from molecule_editor.core.overlay import clone_overlay_as_plain_molecule

            extracted = clone_overlay_as_plain_molecule(mol)
            self._add_molecule(extracted, activate=True)
            self.statusBar().showMessage("表示中の重ね合わせを通常分子として抽出しました", 4000)
