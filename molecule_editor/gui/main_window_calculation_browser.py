from __future__ import annotations

import math
from typing import List, Optional, Tuple

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.config.constants import CRYSTAL_VIEW_LABELS
from molecule_editor.core.documents import DocumentKind, document_kind_for_molecule, document_label
from molecule_editor.core.models import Molecule
from molecule_editor.core.molecule_io import molecule_summary_text
from molecule_editor.gui.numeric_controls import NumericSpinSlider, disable_wheel
from molecule_editor.gui.main_window_constants import (
    FREQUENCY_ROLE,
    GAUSSIAN_JOB_TYPE_LABELS,
    SUMMARY_ROLE,
    TD_STATE_ROLE,
    TREE_KIND_ROLE,
    TREE_SUMMARY_LAZY_ROLE,
)
from molecule_editor.gui.calculation_browser.lazy_mixins import (
    LazyCalculationBrowserDialogActionsMixin,
    LazyCalculationBrowserToolAreaMixin,
)


class CalculationBrowserMixin(LazyCalculationBrowserToolAreaMixin, LazyCalculationBrowserDialogActionsMixin):
    def _energy_text(self, mol: Molecule) -> str:
            energy = mol.metadata.get("latest_energy_hartree")
            if energy is None:
                return ""
            try:
                return f": E={float(energy):.10f}"
            except Exception:
                return f": E={energy}"

    def _gaussian_step_label(self, mol: Molecule, ordinal: int) -> str:
            job_type = str(mol.metadata.get("job_type") or "")
            if job_type == "IRC":
                label = f"IRC.{mol.metadata.get('irc_step') or ordinal}"
            elif job_type == "Scan":
                label = f"Scan.{mol.metadata.get('optimization_step') or ordinal}"
            else:
                label = f"Opt.{mol.metadata.get('optimization_step') or ordinal}"
            return f"{label}{self._energy_text(mol)}"

    def _gaussian_job_type_label(self, job_type: str) -> str:
            return GAUSSIAN_JOB_TYPE_LABELS.get(job_type, job_type)

    def _gaussian_item_summary(self, mol: Molecule, level: str) -> str:
            md = mol.metadata
            if level == "file":
                return str(md.get("file_summary") or "")
            if level == "job":
                return str(md.get("job_summary") or "")
            if level == "step":
                return str(md.get("step_summary") or md.get("job_summary") or "")
            return str(md.get("job_summary") or md.get("step_summary") or "")

    def _gaussian_state_summary(self, state: dict) -> str:
            parts = [str(state.get("line") or "").rstrip()]
            try:
                parts.append("")
                parts.append(f"State: {int(state.get('index', 0))}")
                parts.append(f"Energy: {float(state.get('energy_ev')):.6f} eV")
                parts.append(f"Wavelength: {float(state.get('wavelength_nm')):.3f} nm")
                parts.append(f"Oscillator strength: {float(state.get('oscillator_strength')):.6f}")
            except Exception:
                pass
            return "\n".join(p for p in parts if p is not None).rstrip()

    def _gaussian_history_summary_item(
            self,
            parent: QtWidgets.QTreeWidgetItem,
            title: str,
            summary: object,
            kind: str,
        ) -> Optional[QtWidgets.QTreeWidgetItem]:
            is_lazy = bool(getattr(summary, "molevia_lazy_text", False))
            if is_lazy:
                child = QtWidgets.QTreeWidgetItem([title])
                child.setData(0, QtCore.Qt.UserRole, None)
                child.setData(0, SUMMARY_ROLE, summary)
                child.setData(0, TREE_KIND_ROLE, kind)
                child.setData(0, TREE_SUMMARY_LAZY_ROLE, "")
                parent.addChild(child)
                return child
            text = (summary or "").strip() if isinstance(summary, str) else str(summary or "").strip()
            if not text:
                return None
            child = QtWidgets.QTreeWidgetItem([title])
            child.setData(0, QtCore.Qt.UserRole, None)
            self._set_tree_item_summary(child, text, kind)
            parent.addChild(child)
            return child

    def _calculation_result_text_for_current_item(self) -> str:
            item = self.tree.currentItem()
            mol = self.view.molecule
            if item is None:
                return ""
            kind = str(item.data(0, TREE_KIND_ROLE) or "")
            if hasattr(self, "_resolve_tree_item_summary"):
                lazy = str(item.data(0, TREE_SUMMARY_LAZY_ROLE) or "")
                if lazy:
                    summary = self._resolve_tree_item_summary(item)
                else:
                    summary = str(item.data(0, SUMMARY_ROLE) or "")
            else:
                summary = str(item.data(0, SUMMARY_ROLE) or "")
            summary = summary.strip()
            if kind.startswith("gaussian"):
                title = item.text(0)
                out = [f"{title}", "=" * max(6, min(80, len(title)))]
                if summary:
                    out.extend(["", summary])
                idx = item.data(0, QtCore.Qt.UserRole)
                if idx is not None:
                    try:
                        active = self.molecules[int(idx)]
                    except Exception:
                        active = mol
                    if active is not None:
                        md = active.metadata
                        if kind in {"gaussian_job", "gaussian_step"}:
                            extra_sections = [
                                ("SCF履歴", md.get("scf_history_summary")),
                                ("最適化/Scan/IRC収束履歴", md.get("optimization_history_summary")),
                                ("TD-DFT励起状態", md.get("td_states_summary")),
                                ("Dipole moment", md.get("dipole_moment_summary")),
                                ("原子電荷", md.get("charge_population_summary")),
                                ("NMR shielding", md.get("nmr_shieldings_summary")),
                                ("警告/エラー", md.get("gaussian_messages_summary")),
                            ]
                            for label, text in extra_sections:
                                is_lazy_text = bool(getattr(text, "molevia_lazy_text", False))
                                if is_lazy_text and not getattr(text, "is_resolved", False):
                                    try:
                                        from molecule_editor.core.ux_responsiveness import current_ux_input

                                        input_context = current_ux_input()
                                    except Exception:
                                        input_context = None
                                    if input_context is not None and input_context.input_type == "tree_navigation":
                                        text = ""
                                    else:
                                        # A calculation-details view is an explicit request for details,
                                        # so resolving here is allowed.  Tree-navigation side refreshes are
                                        # handled above and do not force resolution.
                                        text = str(text).strip()
                                else:
                                    text = str(text or "").strip()
                                if text and text not in out:
                                    out.extend(["", "-" * 30, label, text])
                return "\n".join(out).rstrip() + "\n"
            if mol is not None and document_kind_for_molecule(mol) == DocumentKind.CALCULATION:
                return molecule_summary_text(mol)
            return ""

    def _final_molecule_index_for_job(self, job_mols: List[Molecule]) -> Optional[int]:
            if not job_mols:
                return None
            target = job_mols[-1]
            for idx, mol in enumerate(self.molecules):
                if mol is target:
                    return idx
            return None


    def _apply_current_force_arrows(self) -> None:
            mol = self.view.molecule
            item = self.tree.currentItem()
            kind = str(item.data(0, TREE_KIND_ROLE) or "") if item is not None else ""
            job_type = str(mol.metadata.get("job_type") or "") if mol is not None else ""

            # Force arrows are only meaningful for the third-layer optimization
            # structure items.  Do not show them on file/job/frequency/IRC items.
            if (
                not self._force_arrows_enabled
                or mol is None
                or kind != "gaussian_step"
                or job_type not in {"構造最適化", "TD-DFT構造最適化"}
            ):
                self.view.clear_force_arrows()
                return

            forces = mol.metadata.get("forces_hartree_per_bohr") or []
            if forces:
                self.view.set_force_arrows(
                    forces,
                    visible=True,
                    scale_mode=self._force_arrow_scale_mode,
                    absolute_scale=self._force_arrow_absolute_scale,
                    max_length=self._force_arrow_max_length,
                )
            else:
                self.view.clear_force_arrows()

    def _toggle_force_arrows(self, checked: bool) -> None:
            self._force_arrows_enabled = bool(checked)
            self._apply_current_force_arrows()

    def _toggle_vibration_direction_arrows(self, checked: bool) -> None:
            self._vibration_direction_arrows_enabled = bool(checked)
            self._update_vibration_direction_arrows()

    def _update_vibration_direction_arrows(self) -> None:
            if (
                self._vibration_direction_arrows_enabled
                and self._vibration_molecule is not None
                and self._vibration_vectors
            ):
                self.view.set_force_arrows(
                    self._vibration_vectors,
                    visible=True,
                    scale_mode=self._vibration_arrow_scale_mode,
                    absolute_scale=self._vibration_arrow_absolute_scale,
                    max_length=self._vibration_arrow_max_length,
                )
            else:
                # Do not call _apply_current_force_arrows here: vibration selection
                # is not an optimization-step item, and this function is responsible
                # for the transient vibration-direction overlay only.
                self.view.clear_force_arrows()

    def _animation_interval_ms(self) -> int:
            # Larger speed value means faster playback.
            return max(20, int(round(1200.0 / max(1, int(self._animation_speed)))))

    def _set_gaussian_animation_settings(self, mode: str, reverse: bool, speed: int) -> None:
            if mode not in {"once", "loop", "pingpong"}:
                mode = "loop"
            self._animation_playback_mode = mode
            self._animation_reverse = bool(reverse)
            self._animation_speed = max(1, min(100, int(speed)))
            if self._animation_timer.isActive():
                self._animation_timer.setInterval(self._animation_interval_ms())
            self._sync_animation_dialog_controls()

    def _sync_animation_dialog_controls(self) -> None:
            running = self._animation_timer.isActive()
            self._sync_tool_animation_controls()
            for dialog in list(self._energy_plot_dialogs):
                if not dialog.isVisible():
                    self._energy_plot_dialogs.remove(dialog)
                    continue
                dialog.set_animation_settings(
                    self._animation_playback_mode,
                    self._animation_reverse,
                    self._animation_speed,
                )
                dialog.set_animation_running(running)

    def _start_gaussian_animation(self, label: str = "Animation") -> None:
            del label
            mol = self.view.molecule
            frames = self._job_molecules_for(mol)
            if len(frames) < 2:
                self.statusBar().showMessage("アニメーション可能なフレームがありません", 3000)
                self._sync_animation_dialog_controls()
                return

            self._animation_molecules = frames
            try:
                current_index = frames.index(mol)
            except ValueError:
                current_index = len(frames) - 1 if self._animation_reverse else 0

            self._animation_index = current_index
            self._animation_direction = -1 if self._animation_reverse else 1
            self._display_animation_frame(frames[self._animation_index])
            self._animation_timer.start(self._animation_interval_ms())
            self._sync_animation_dialog_controls()
            self.statusBar().showMessage("アニメーションを開始しました", 3000)

    def _set_animation_tree_marker(self, mol: Optional[Molecule]) -> None:
            """Mark the currently displayed animation frame without changing selection."""
            if self._animation_tree_marker_item is not None:
                old_item = self._animation_tree_marker_item
                if self._animation_tree_marker_font is not None:
                    old_item.setFont(0, self._animation_tree_marker_font)
                if self._animation_tree_marker_background is not None:
                    old_item.setBackground(0, self._animation_tree_marker_background)
                else:
                    old_item.setBackground(0, QtGui.QBrush())

            self._animation_tree_marker_item = None
            self._animation_tree_marker_font = None
            self._animation_tree_marker_background = None

            if mol is None:
                return
            item = self._mol_tree_items.get(id(mol))
            if item is None:
                return

            self._animation_tree_marker_item = item
            self._animation_tree_marker_font = QtGui.QFont(item.font(0))
            self._animation_tree_marker_background = QtGui.QBrush(item.background(0))

            font = QtGui.QFont(item.font(0))
            font.setBold(True)
            item.setFont(0, font)
            item.setBackground(0, QtGui.QBrush(QtGui.QColor(255, 238, 160)))

    def _display_animation_frame(self, mol: Molecule) -> None:
            """Display an animation frame without stealing tree selection/focus."""
            self._display_molecule_from_tree(mol, reset_camera=False)
            self._set_animation_tree_marker(mol)
            self._apply_current_force_arrows()
            self._sync_energy_plot_selection(mol)

    def _select_molecule_in_tree(self, mol: Molecule) -> None:
            item = self._mol_tree_items.get(id(mol))
            if item is None:
                self._display_molecule_from_tree(mol, reset_camera=False)
                self._apply_current_force_arrows()
                self.refresh_coordinate_text()
                self._sync_energy_plot_selection(mol)
                return
            self.tree.setCurrentItem(item)

    def _register_energy_plot_dialog(self, dialog: PlotDialog) -> None:
            self._energy_plot_dialogs.append(dialog)
            dialog.animationSettingsChanged.connect(self._set_gaussian_animation_settings)
            dialog.animationStartRequested.connect(lambda: self._start_gaussian_animation("EnergyPlot"))
            dialog.animationStopRequested.connect(self._stop_gaussian_animation)
            dialog.set_animation_settings(
                self._animation_playback_mode,
                self._animation_reverse,
                self._animation_speed,
            )
            dialog.set_animation_running(self._animation_timer.isActive())

            def remove_dialog() -> None:
                if dialog in self._energy_plot_dialogs:
                    self._energy_plot_dialogs.remove(dialog)

            dialog.finished.connect(lambda _result: remove_dialog())

    def _sync_energy_plot_selection(self, mol: Optional[Molecule] = None) -> None:
            target = mol or self.view.molecule
            if target is None:
                return
            for dialog in list(self._energy_plot_dialogs):
                if dialog.isVisible():
                    dialog.set_selected_payload(target)
                else:
                    self._energy_plot_dialogs.remove(dialog)

    def _advance_gaussian_animation(self) -> None:
            if not self._animation_molecules:
                self._stop_gaussian_animation()
                return

            n = len(self._animation_molecules)
            if n < 2:
                self._stop_gaussian_animation()
                return

            next_index = self._animation_index + self._animation_direction

            if next_index < 0 or next_index >= n:
                if self._animation_playback_mode == "once":
                    self._stop_gaussian_animation()
                    return
                if self._animation_playback_mode == "loop":
                    next_index = n - 1 if self._animation_direction < 0 else 0
                elif self._animation_playback_mode == "pingpong":
                    self._animation_direction *= -1
                    next_index = self._animation_index + self._animation_direction
                    if next_index < 0 or next_index >= n:
                        self._stop_gaussian_animation()
                        return
                else:
                    next_index = n - 1 if self._animation_direction < 0 else 0

            self._animation_index = next_index
            self._display_animation_frame(self._animation_molecules[self._animation_index])

    def _stop_gaussian_animation(self) -> None:
            was_running = self._animation_timer.isActive()
            self._animation_timer.stop()
            self._animation_molecules = []
            self._set_animation_tree_marker(None)
            self._sync_animation_dialog_controls()
            if was_running:
                self.statusBar().showMessage("アニメーションを停止しました", 2000)



























