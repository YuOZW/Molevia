from __future__ import annotations

import math
from typing import List, Optional, Tuple

from PySide6 import QtWidgets

from molecule_editor.core.models import Molecule
from molecule_editor.gui.main_window_constants import FREQUENCY_ROLE, TD_STATE_ROLE


class CalculationBrowserDialogActionsMixin:
    def _show_energy_plot_dialog(self) -> None:
            mol = self.view.molecule
            frames = self._job_molecules_for(mol)
            from molecule_editor.core.gaussian.scans import energy_profile_from_molecules

            profile = energy_profile_from_molecules(frames)
            points = [(p.step, p.energy_hartree) for p in profile]
            payloads: List[object] = [p.molecule for p in profile]

            def show_frame(payload: object) -> None:
                if isinstance(payload, Molecule):
                    self._stop_gaussian_animation()
                    self._select_molecule_in_tree(payload)

            x_max = max((p[0] for p in points), default=0.0)
            from molecule_editor.gui.plot_widgets import PlotDialog

            dialog = PlotDialog(
                points,
                "Energy vs step",
                "Step",
                "Energy / Hartree",
                stems=False,
                payloads=payloads,
                point_callback=show_frame,
                enable_animation_controls=True,
                x_bounds_override=(0.0, x_max + 1.0),
                parent=self,
            )
            self._register_energy_plot_dialog(dialog)
            if self.view.molecule is not None:
                dialog.set_selected_payload(self.view.molecule)
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()


    def _show_calculation_timeline_dialog(self) -> None:
            mol = self.view.molecule
            frames = self._job_molecules_for(mol) or ([mol] if mol is not None else [])
            from molecule_editor.core.gaussian.scans import energy_profile_from_molecules
            from molecule_editor.gui.calculation_browser.timeline_panel import TimelineDialog

            profile = energy_profile_from_molecules(frames)

            def show_frame(payload: object) -> None:
                if isinstance(payload, Molecule):
                    self._stop_gaussian_animation()
                    self._select_molecule_in_tree(payload)

            dialog = TimelineDialog(frames, profile, point_callback=show_frame, parent=self)
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()


    def _export_energy_profile_csv(self) -> None:
            mol = self.view.molecule
            frames = self._job_molecules_for(mol) or ([mol] if mol is not None else [])
            from molecule_editor.core.gaussian.scans import energy_profile_csv, energy_profile_from_molecules

            profile = energy_profile_from_molecules(frames)
            default_name = "energy_profile.csv"
            if mol is not None and mol.path:
                try:
                    from pathlib import Path
                    default_name = f"{Path(mol.path).stem}_energy_profile.csv"
                except Exception:
                    pass
            self._write_text_export("Energy profile CSVを書き出し", default_name, energy_profile_csv(profile), "CSV (*.csv);;すべてのファイル (*.*)")


    def _show_calculation_tables_dialog(self) -> None:
            mol = self.view.molecule
            frames = self._job_molecules_for(mol) or ([mol] if mol is not None else [])
            from molecule_editor.core.gaussian.parser import gaussian_analysis_from_molecules
            from molecule_editor.gui.calculation_browser.results_table import ResultsTableDialog

            summary = gaussian_analysis_from_molecules(frames)
            dialog = ResultsTableDialog(summary.tables, parent=self)
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()


    def _start_frequency_animation(self, mol: Molecule, freq: dict) -> None:
            self._stop_frequency_animation(restore=True)
            vectors = freq.get("displacements") or []
            if not vectors:
                self.statusBar().showMessage("この振動数に対応する基準振動変位ベクトルが見つかりません", 4000)
                return
            if len(vectors) != len(mol.atoms):
                self.statusBar().showMessage("基準振動ベクトル数が原子数と一致しません", 4000)
                return

            self._vibration_molecule = mol
            self._vibration_vectors = [
                (float(v[0]), float(v[1]), float(v[2]))
                for v in vectors
            ]
            self._vibration_original_positions = [
                (float(atom.x), float(atom.y), float(atom.z))
                for atom in mol.atoms
            ]
            self._vibration_phase = 0.0
            interval = int(mol.metadata.get("vibration_interval_ms", 33) or 33)
            self.view.set_force_interactive_atom_quality(True)
            self._update_vibration_direction_arrows()
            self._vibration_timer.start(max(16, interval))
            self.statusBar().showMessage(
                f"Vibration animation started: Freq.{freq.get('index', '')}",
                3000,
            )


    def _advance_frequency_animation(self) -> None:
            mol = self._vibration_molecule
            if mol is None or not self._vibration_vectors or not self._vibration_original_positions:
                self._vibration_timer.stop()
                return
            if len(mol.atoms) != len(self._vibration_vectors):
                self._vibration_timer.stop()
                return

            amplitude = float(mol.metadata.get("vibration_amplitude", 0.5) or 0.5)
            self._vibration_phase += (2.0 * math.pi) / 24.0
            scale = amplitude * math.sin(self._vibration_phase)

            for atom, p0, dv in zip(mol.atoms, self._vibration_original_positions, self._vibration_vectors):
                atom.x = p0[0] + scale * dv[0]
                atom.y = p0[1] + scale * dv[1]
                atom.z = p0[2] + scale * dv[2]
            from molecule_editor.core.geometry_stats import mark_molecule_geometry_changed
            mark_molecule_geometry_changed(mol)

            # Do not mark the molecule as modified; this is a transient visualization.
            # Keep the same atom polygon quality as interactive rotation for smoother playback.
            self.view.refresh_scene(reset_camera=False)


    def _stop_frequency_animation(self, restore: bool = True) -> None:
            was_active = self._vibration_timer.isActive()
            if was_active:
                self._vibration_timer.stop()
            mol = self._vibration_molecule
            if was_active or mol is not None or self._vibration_vectors:
                self.view.clear_force_arrows()
                self.view.set_force_interactive_atom_quality(False)
            if restore and mol is not None and self._vibration_original_positions:
                for atom, p0 in zip(mol.atoms, self._vibration_original_positions):
                    atom.x, atom.y, atom.z = p0
                from molecule_editor.core.geometry_stats import mark_molecule_geometry_changed
                mark_molecule_geometry_changed(mol)
                if self.view.molecule is mol:
                    self.view.refresh_scene(reset_camera=False)
                    self.refresh_coordinate_text()
            self._vibration_molecule = None
            self._vibration_vectors = []
            self._vibration_original_positions = []
            self._vibration_phase = 0.0


    def _calculation_molecules_for(self, mol: Optional[Molecule]) -> List[Molecule]:
            if mol is None:
                return []
            # Prefer the current Gaussian job frames.  FCHK/Cube are single-structure
            # calculation documents and simply return themselves.
            frames = self._job_molecules_for(mol)
            return frames or [mol]


    def _frequencies_for_current_job(self, mol: Optional[Molecule]) -> List[dict]:
            for frame in self._calculation_molecules_for(mol):
                freqs = frame.metadata.get("frequencies")
                if getattr(freqs, "molevia_lazy_list", False) and not getattr(freqs, "is_resolved", False):
                    preview = list(frame.metadata.get("frequency_preview_modes") or [])
                    if preview:
                        return preview
                    continue
                if freqs:
                    return list(freqs)
            return []


    def _td_states_for_current_job(self, mol: Optional[Molecule]) -> List[dict]:
            for frame in self._calculation_molecules_for(mol):
                states = frame.metadata.get("td_states") or []
                if states:
                    return list(states)
            return []


    def _orbital_records_for_current_molecule(self, mol: Optional[Molecule], *, resolve_lazy: bool = False) -> List[dict]:
            if mol is None:
                return []
            analysis = mol.metadata.get("orbital_analysis")
            if analysis is not None:
                if getattr(analysis, "molevia_lazy_dict", False) and not getattr(analysis, "is_resolved", False):
                    if not resolve_lazy:
                        return []
                    try:
                        from molecule_editor.core.gaussian_lazy import resolve_gaussian_detail_payload

                        analysis = resolve_gaussian_detail_payload(analysis, detail="calculation_browser_orbitals", section="orbital_analysis")
                    except Exception:
                        analysis = {}
                if analysis and analysis.get("orbitals"):
                    return list(analysis.get("orbitals") or [])
            fchk = mol.metadata.get("fchk") or {}
            return list(fchk.get("orbitals") or [])


    def _property_tables_for_current_molecule(self, mol: Optional[Molecule]):  # noqa: ANN201
            if mol is None:
                return []
            from molecule_editor.core.property_tables import property_tables_for_molecule

            return list(property_tables_for_molecule(mol))


    def _select_atom_index_from_property_table(self, atom_index: int) -> None:
            mol = self.view.molecule
            if mol is None:
                return
            try:
                idx = int(atom_index)
            except Exception:
                return
            if not (0 <= idx < len(mol.atoms)):
                return
            if hasattr(self.view, "_set_selected_atoms"):
                self.view._set_selected_atoms([idx], emit=True)
            else:
                self.view.selected_atoms = [idx]
            try:
                self.refresh_coordinate_text()
            except Exception:
                pass
            self.statusBar().showMessage(f"Atom {idx + 1} selected from property table", 3000)


    def _select_orbital_index_from_property_table(self, orbital_index: int) -> None:
            mol = self.view.molecule
            if mol is not None:
                try:
                    mol.metadata["selected_orbital_index"] = int(orbital_index)
                except Exception:
                    pass
            self.statusBar().showMessage(f"MO {orbital_index} selected", 3000)


    def _show_property_tables_dialog(self, tables=None) -> None:  # noqa: ANN001
            mol = self.view.molecule
            if tables is None or isinstance(tables, bool):
                tables = self._property_tables_for_current_molecule(mol)
            from molecule_editor.gui.property_tables_dialog import PropertyTablesDialog

            dialog = PropertyTablesDialog(tables, parent=self)
            dialog.atomSelected.connect(self._select_atom_index_from_property_table)
            dialog.orbitalSelected.connect(self._select_orbital_index_from_property_table)
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()


    def _frequency_modes_for_current_job(self, mol: Optional[Molecule]):  # noqa: ANN201
            frames = self._calculation_molecules_for(mol)
            from molecule_editor.core.gaussian.frequencies import frequency_modes_from_molecules

            return frequency_modes_from_molecules(frames)


    def _td_state_models_for_current_job(self, mol: Optional[Molecule]):  # noqa: ANN201
            frames = self._calculation_molecules_for(mol)
            from molecule_editor.core.gaussian.td import td_states_from_molecules

            return td_states_from_molecules(frames)


    def _select_frequency_by_index(self, index: int) -> None:
            item = self._find_tree_item_by_payload_index(FREQUENCY_ROLE, index)
            if item is not None:
                self.tree.setCurrentItem(item)
                return
            freq = self._frequency_mode_payload_by_index(index)
            mol = self.view.molecule
            if mol is None or freq is None:
                return
            self._start_frequency_animation(mol, freq)


    def _frequency_mode_payload_by_index(self, index: int) -> Optional[dict]:
            try:
                target = int(index)
            except Exception:
                return None
            for mode in self._frequency_modes_for_current_job(self.view.molecule):
                try:
                    if int(getattr(mode, "index", -1)) != target:
                        continue
                except Exception:
                    continue
                raw = dict(getattr(mode, "raw", {}) or {})
                raw.setdefault("index", int(getattr(mode, "index", target)))
                raw.setdefault("frequency", float(getattr(mode, "frequency_cm1")))
                raw.setdefault("displacements", list(getattr(mode, "displacements", ()) or ()))
                if getattr(mode, "ir_intensity", None) is not None:
                    raw.setdefault("ir_intensity", getattr(mode, "ir_intensity"))
                if getattr(mode, "raman_activity", None) is not None:
                    raw.setdefault("raman_activity", getattr(mode, "raman_activity"))
                if getattr(mode, "reduced_mass", None) is not None:
                    raw.setdefault("reduced_mass", getattr(mode, "reduced_mass"))
                if getattr(mode, "force_constant", None) is not None:
                    raw.setdefault("force_constant", getattr(mode, "force_constant"))
                return raw
            return None


    def _select_td_state_by_index(self, index: int) -> None:
            item = self._find_tree_item_by_payload_index(TD_STATE_ROLE, index)
            if item is not None:
                self.tree.setCurrentItem(item)


    def _find_tree_item_by_payload_index(self, role: int, index: int) -> Optional[QtWidgets.QTreeWidgetItem]:
            def visit(item: QtWidgets.QTreeWidgetItem) -> Optional[QtWidgets.QTreeWidgetItem]:
                payload = item.data(0, role)
                if isinstance(payload, dict):
                    try:
                        if int(payload.get("index")) == int(index):
                            return item
                    except Exception:
                        pass
                for child_i in range(item.childCount()):
                    found = visit(item.child(child_i))
                    if found is not None:
                        return found
                return None

            for i in range(self.tree.topLevelItemCount()):
                found = visit(self.tree.topLevelItem(i))
                if found is not None:
                    return found
            return None


    def _frequency_scale_factor_for_current_job(self) -> float:
            mol = self.view.molecule
            if mol is None:
                return 1.0
            try:
                value = float(mol.metadata.get("frequency_scale_factor", 1.0) or 1.0)
            except Exception:
                return 1.0
            return value if value > 0.0 and math.isfinite(value) else 1.0


    def _show_ir_spectrum_dialog(self) -> None:
            modes = self._frequency_modes_for_current_job(self.view.molecule)
            from molecule_editor.gui.calculation_browser.spectrum_panel import make_frequency_spectrum_dialog

            dialog = make_frequency_spectrum_dialog(modes, "ir", peak_callback=self._select_frequency_by_index, parent=self, scale_factor=self._frequency_scale_factor_for_current_job())
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()


    def _show_raman_spectrum_dialog(self) -> None:
            modes = self._frequency_modes_for_current_job(self.view.molecule)
            from molecule_editor.gui.calculation_browser.spectrum_panel import make_frequency_spectrum_dialog

            dialog = make_frequency_spectrum_dialog(modes, "raman", peak_callback=self._select_frequency_by_index, parent=self, scale_factor=self._frequency_scale_factor_for_current_job())
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()


    def _show_mo_energy_table_dialog(self) -> None:
            mol = self.view.molecule
            if mol is None:
                return
            from molecule_editor.core.property_tables import orbital_energy_table_from_molecule

            analysis = mol.metadata.get("orbital_analysis")
            if getattr(analysis, "molevia_lazy_dict", False) and not getattr(analysis, "is_resolved", False):
                from molecule_editor.core.gaussian_lazy import resolve_gaussian_detail_payload

                mol.metadata["orbital_analysis"] = resolve_gaussian_detail_payload(analysis, detail="mo_energy_table", section="orbital_analysis")
            self._show_property_tables_dialog([orbital_energy_table_from_molecule(mol)])


    def _show_mo_energy_diagram_dialog(self) -> None:
            mol = self.view.molecule
            orbitals = self._orbital_records_for_current_molecule(mol, resolve_lazy=True)
            points: List[Tuple[float, float]] = []
            payloads: List[object] = []
            for orbital in orbitals:
                try:
                    idx = int(orbital.get("index"))
                    ev = orbital.get("energy_ev")
                    if ev is None and orbital.get("energy_hartree") is not None:
                        ev = float(orbital.get("energy_hartree")) * 27.211386245988
                    points.append((float(idx), float(ev)))
                    payloads.append(idx)
                except Exception:
                    continue
            from molecule_editor.gui.plot_widgets import PlotDialog

            dialog = PlotDialog(points, "MO energy diagram", "MO index", "Energy / eV", stems=True, payloads=payloads, point_callback=self._select_orbital_index_from_property_table, parent=self)
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()


    def _show_charge_population_dialog(self) -> None:
            mol = self.view.molecule
            if mol is None:
                return
            from molecule_editor.core.property_tables import (
                charge_population_kinds,
                charge_table_from_molecule,
                select_charge_population,
            )

            kinds = charge_population_kinds(mol)
            if len(kinds) > 1:
                current = str(mol.metadata.get("charge_population_kind") or kinds[0])
                try:
                    current_index = kinds.index(current)
                except ValueError:
                    current_index = 0
                selected, ok = QtWidgets.QInputDialog.getItem(
                    self,
                    "原子電荷",
                    "Population",
                    list(kinds),
                    current_index,
                    False,
                )
                if not ok:
                    return
                select_charge_population(mol, str(selected))

            table = charge_table_from_molecule(mol)
            if table.rows:
                self._show_property_tables_dialog([table])
                return
            text = str(mol.metadata.get("charge_population_summary") or "")
            if not text.strip():
                fchk = mol.metadata.get("fchk") or {}
                text = str(fchk.get("charge_population_summary") or "")
            self._show_text_dialog("原子電荷", text or "原子電荷は検出されませんでした。")


    def _show_nmr_table_dialog(self) -> None:
            mol = self.view.molecule
            if mol is None:
                return
            from molecule_editor.core.property_tables import nmr_table_from_molecule

            table = nmr_table_from_molecule(mol)
            if table.rows:
                self._show_property_tables_dialog([table])
                return
            self._show_text_dialog("NMR shielding", str(mol.metadata.get("nmr_shieldings_summary") or "NMR shielding は検出されませんでした。"))


    def _apply_charge_labels_from_current(self) -> None:
            mol = self.view.molecule
            if mol is None:
                return
            from molecule_editor.core.property_tables import apply_property_labels_from_table, charge_table_from_molecule

            table = charge_table_from_molecule(mol)
            charges = [row.get("charge") for row in table.rows]
            if charges and len(charges) == len(mol.atoms):
                for atom, q in zip(mol.atoms, charges):
                    try:
                        atom.charge = float(q)
                    except Exception:
                        pass
            apply_property_labels_from_table(mol, table, value_key="charge", label="Atomic charge")
            self._set_atom_label_mode("property")
            self.statusBar().showMessage("原子電荷ラベルを表示しました", 3000)


    def _apply_nmr_labels_from_current(self) -> None:
            mol = self.view.molecule
            if mol is None:
                return
            from molecule_editor.core.property_tables import apply_property_labels_from_table, nmr_table_from_molecule

            count = apply_property_labels_from_table(mol, nmr_table_from_molecule(mol), value_key="isotropic", label="NMR isotropic shielding")
            if count:
                self._set_atom_label_mode("property")
                self.statusBar().showMessage("NMR shieldingラベルを表示しました", 3000)
            else:
                self.statusBar().showMessage("NMR shielding は検出されませんでした", 3000)


    def _export_property_tables_csv(self) -> None:
            mol = self.view.molecule
            if mol is None:
                return
            from molecule_editor.core.property_tables import property_tables_export_bundle

            bundle = property_tables_export_bundle(mol)
            if not bundle:
                self.statusBar().showMessage("MO / charge / NMR table は検出されませんでした", 3000)
                return
            parts: list[str] = []
            for name, csv_text in bundle.items():
                parts.append(f"# {name}\n{csv_text.rstrip()}\n")
            default_name = "property_tables.csv"
            self._write_text_export("MO / charge / NMR CSVを書き出し", default_name, "\n".join(parts), "CSV (*.csv);;すべてのファイル (*.*)")


    def _current_dipole_vector(self, mol: Optional[Molecule]) -> Optional[Tuple[float, float, float]]:
            if mol is None:
                return None
            moment = mol.metadata.get("dipole_moment_debye") or (mol.metadata.get("fchk") or {}).get("dipole_moment_debye")
            if not isinstance(moment, dict):
                return None
            try:
                return (float(moment.get("x", 0.0)), float(moment.get("y", 0.0)), float(moment.get("z", 0.0)))
            except Exception:
                return None


    def _toggle_dipole_arrow(self, checked: bool) -> None:
            self._dipole_arrow_enabled = bool(checked)
            self._apply_current_dipole_arrow()


    def _apply_current_dipole_arrow(self) -> None:
            if not self._dipole_arrow_enabled:
                self.view.clear_dipole_arrow()
                return
            vector = self._current_dipole_vector(self.view.molecule)
            if vector is None:
                self.view.clear_dipole_arrow()
                return
            self.view.set_dipole_arrow(vector, visible=True, scale=self._dipole_arrow_scale, max_length=self._dipole_arrow_max_length)


    def _show_dipole_summary_dialog(self) -> None:
            mol = self.view.molecule
            if mol is None:
                return
            text = str(mol.metadata.get("dipole_moment_summary") or (mol.metadata.get("fchk") or {}).get("dipole_moment_summary") or "")
            self._show_text_dialog("Dipole moment", text or "Dipole moment は検出されませんでした。")


    def _show_absorption_spectrum_dialog(self) -> None:
            states = self._td_state_models_for_current_job(self.view.molecule)
            from molecule_editor.gui.calculation_browser.spectrum_panel import make_td_spectrum_dialog

            dialog = make_td_spectrum_dialog(states, peak_callback=self._select_td_state_by_index, parent=self)
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()

