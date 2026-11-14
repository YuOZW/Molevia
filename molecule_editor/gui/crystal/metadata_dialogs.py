from __future__ import annotations

from typing import List

from PySide6 import QtWidgets

from molecule_editor.gui.message_boxes import modal_dialogs_suppressed


class CrystalMetadataDialogsMixin:
    def _show_crystal_text_dialog(self, title: str, text: str) -> None:
            if modal_dialogs_suppressed():
                try:
                    self.statusBar().showMessage(f"{title}: {str(text).splitlines()[0] if text else ''}", 5000)
                except Exception:
                    pass
                return
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle(title)
            dlg.resize(760, 560)
            layout = QtWidgets.QVBoxLayout(dlg)
            editor = QtWidgets.QPlainTextEdit(dlg)
            editor.setReadOnly(True)
            editor.setPlainText(text)
            layout.addWidget(editor)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close, parent=dlg)
            buttons.rejected.connect(dlg.reject)
            layout.addWidget(buttons)
            dlg.exec()

    def show_crystal_read_warnings(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            summary = mol.metadata.get("crystal_summary") or {}
            report = mol.metadata.get("cif_diagnostics_report") or summary.get("metadata", {}).get("cif_diagnostics_report")
            crystal = mol.metadata.get("crystal_structure")
            if not report and crystal is not None:
                from molecule_editor.crystal.lazy_analysis import ensure_cif_diagnostics

                report = ensure_cif_diagnostics(crystal)
                mol.metadata["cif_diagnostics_report"] = report
                summary = crystal.summary_dict()
                mol.metadata["crystal_summary"] = summary
            if report:
                from molecule_editor.crystal.cif_validation import cif_diagnostics_text

                self._show_crystal_text_dialog("CIF診断", cif_diagnostics_text(report))
                return
            warnings = summary.get("read_warnings") or []
            if not warnings:
                raw_meta = summary.get("metadata") or {}
                warnings = raw_meta.get("read_warnings") or []
            lines = []
            counts: dict[str, int] = {}
            if warnings:
                for i, item in enumerate(warnings, start=1):
                    if isinstance(item, dict):
                        severity = str(item.get("severity", "warning"))
                        counts[severity] = counts.get(severity, 0) + 1
                        code = item.get("code", "")
                        message = item.get("message", "")
                        lines.append(f"{i}. [{severity}] {code}\n   {message}")
                    else:
                        lines.append(f"{i}. {item}")
            else:
                lines.append("CIF読込時の警告はありません。")
            if counts:
                lines.insert(0, "Severity summary: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
            text = "\n\n".join(lines)
            self._show_crystal_text_dialog("CIF読込警告", text)

    def show_crystal_metadata_dialog(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            crystal = mol.metadata.get("crystal_structure")
            if crystal is not None:
                from molecule_editor.crystal.lazy_analysis import ensure_crystal_details

                ensure_crystal_details(crystal)
                summary = crystal.summary_dict()
                mol.metadata["crystal_summary"] = summary
            else:
                summary = mol.metadata.get("crystal_summary") or {}
            meta = summary.get("metadata") or {}
            lines: List[str] = []
            lines.append(f"Name: {summary.get('name', mol.name)}")
            cell = summary.get("cell") or {}
            if cell:
                lines.append("Cell: a={a}, b={b}, c={c}, alpha={alpha}, beta={beta}, gamma={gamma}".format(**{k: cell.get(k, '—') for k in ('a','b','c','alpha','beta','gamma')}))
            lines.append(f"Space group: {summary.get('space_group_name') or '—'}  No. {summary.get('space_group_number') or '—'}")
            lines.append(f"Asymmetric unit atoms: {summary.get('asymmetric_unit_atoms', '—')}")
            lines.append(f"Symmetry operations: {summary.get('symmetry_operations', '—')}")
            disorder = meta.get("disorder_summary") or {}
            if disorder:
                lines.append("")
                lines.append("Disorder/occupancy:")
                lines.append(f"  partial occupancy sites: {disorder.get('partial_occupancy_sites', 0)}")
                lines.append(f"  disordered sites: {disorder.get('disordered_sites', 0)}")
                lines.append(f"  assemblies: {disorder.get('assemblies', {})}")
                lines.append(f"  groups: {disorder.get('groups', {})}")
            diagnostics = meta.get("cif_diagnostics_report") or mol.metadata.get("cif_diagnostics_report") or {}
            if diagnostics:
                lines.append("")
                lines.append("CIF diagnostics:")
                lines.append(f"  diagnostic count: {diagnostics.get('diagnostic_count', 0)}")
                lines.append(f"  short contacts: {diagnostics.get('short_contact_count', 0)}")
                lines.append(f"  metal coordination candidates: {diagnostics.get('metal_coordination_count', 0)}")
                if diagnostics.get("polymeric_network"):
                    lines.append("  polymeric/infinite network: yes")
            adp = meta.get("adp_summary") or {}
            if adp:
                lines.append("")
                lines.append("ADP:")
                lines.append(f"  anisotropic sites: {adp.get('anisotropic_sites', 0)}")
                lines.append(f"  isotropic sites: {adp.get('isotropic_sites', 0)}")
                lines.append(f"  invalid tensors: {adp.get('invalid_tensors', 0)}")
            std = meta.get("standardization") or {}
            if std:
                lines.append("")
                lines.append("Standardization/spglib:")
                lines.append(f"  available: {std.get('available', False)}")
                lines.append(f"  international symbol: {std.get('international_symbol') or '—'}")
                lines.append(f"  hall number: {std.get('hall_number') or '—'}")
                if std.get("message"):
                    lines.append(f"  message: {std.get('message')}")
            sym_ops = meta.get("symmetry_operations") or []
            if sym_ops:
                lines.append("")
                lines.append("Symmetry operations:")
                for op in list(sym_ops)[:24]:
                    if isinstance(op, dict):
                        lines.append(f"  {op.get('id')}: {op.get('text')}")
                if len(sym_ops) > 24:
                    lines.append(f"  ... {len(sym_ops) - 24} more")
            self._show_crystal_text_dialog("結晶メタデータ", "\n".join(lines))
