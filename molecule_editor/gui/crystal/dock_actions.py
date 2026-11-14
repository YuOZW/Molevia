from __future__ import annotations

from typing import List

from PySide6 import QtCore

from molecule_editor.core.models import Molecule


class CrystalDockActionsMixin:
    def _current_crystal_interactions(self, mol: Molecule) -> List[dict]:
            interactions = mol.metadata.get("crystal_last_interactions")
            if not interactions:
                from molecule_editor.crystal import analyze_interactions

                interactions = analyze_interactions(mol)
                mol.metadata["crystal_last_interactions"] = interactions
            custom = mol.metadata.get("crystal_custom_contacts") or []
            if custom:
                interactions = list(interactions) + [dict(item) for item in custom]
            return [dict(item) for item in interactions]

    def _apply_crystal_contact_highlight_plan(self, plan) -> None:
            atoms = [int(i) for i in getattr(plan, "selected_atom_indices", ())]
            try:
                self.view._set_selected_atoms(atoms, emit=True)
            except Exception:
                pass
            overlays = []
            try:
                overlays = plan.overlay_interactions()
            except Exception:
                overlays = []
            if hasattr(self.view, "set_crystal_highlight_contacts"):
                self.view.set_crystal_highlight_contacts(overlays, visible=bool(overlays))
            self._sync_crystal_actions(self.view.molecule)

    def show_crystal_interaction_dock(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            interactions = self._current_crystal_interactions(mol)
            from molecule_editor.gui.crystal_interaction_dock import CrystalInteractionDock

            dock = getattr(self, "_crystal_interaction_dock", None)
            if dock is None:
                dock = CrystalInteractionDock(self, on_highlight=self._apply_crystal_contact_highlight_plan)
                dock.atomsActivated.connect(lambda atoms: self.view._set_selected_atoms([int(i) for i in atoms], emit=True))
                self.addDockWidget(QtCore.Qt.DockWidgetArea.RightDockWidgetArea, dock)
                self._crystal_interaction_dock = dock
            state = mol.metadata.get("crystal_interaction_dock_state")
            try:
                from molecule_editor.gui.crystal_interaction_dock import CrystalInteractionDockState
                dock.model.state = CrystalInteractionDockState.from_dict(state)
            except Exception:
                pass
            dock.set_interactions(mol, interactions)
            dock.show()
            try:
                mol.metadata["crystal_interaction_dock_state"] = dock.model.state.to_dict()
            except Exception:
                pass
            dock.raise_()

    def show_crystal_motif_search_report(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            interactions = self._current_crystal_interactions(mol)
            from molecule_editor.crystal import search_crystal_motifs, motif_search_report

            motifs = search_crystal_motifs(mol, interactions)
            mol.metadata["crystal_last_motifs"] = [m.as_dict() for m in motifs]
            self._show_text_dialog("Motif search", motif_search_report(motifs))

