from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.models import Molecule
from molecule_editor.core.structure_sets import StructureSet
from molecule_editor.core.frame_topology import molecule_atom_count, molecule_bond_count
from molecule_editor.core.molecule_io import molecule_summary_text as _core_molecule_summary_text
from molecule_editor.core.performance import perf_event, perf_span
from molecule_editor.core.startup_trace import startup_duration, startup_mark, startup_span, startup_timer
from molecule_editor.core.ux_responsiveness import (
    current_ux_input,
    ux_input_accepted,
    ux_input_context,
    ux_input_first_feedback,
    ux_input_settled_if_no_pending,
    ux_input_state_commit,
    ux_input_transaction,
    ux_input_update_metadata,
    ux_input_visual_commit_done,
    ux_input_visual_commit_requested,
)
from molecule_editor.gui.file_open_staging import (
    drain_file_open_post_first_visible_stages_for_tests,
    schedule_file_open_post_first_visible_stage,
)
from molecule_editor.gui.file_tree_batch import FileTreeMutationBatch
from molecule_editor.gui.main_window_constants import (
    FREQUENCY_ROLE,
    SUMMARY_ROLE,
    TD_STATE_ROLE,
    TREE_KIND_ROLE,
    TREE_SUMMARY_LAZY_ROLE,
    TREE_POPULATION_ROLE,
    STRUCTURE_SET_ROLE,
    TREE_TITLE_ROLE,
)


def _legacy_molecule_summary_text():
    """Return the active molecule summary function, preserving legacy monkeypatches.

    ``MainWindowFileActionsMixin`` used to own the tree-summary helpers.  Several
    regression tests and external diagnostics monkeypatch
    ``molecule_editor.gui.main_window_file_actions.molecule_summary_text``.  The
    helpers now live in this module, so resolve the legacy symbol at call time
    instead of binding the core function permanently at import time.
    """
    import sys

    legacy = sys.modules.get("molecule_editor.gui.main_window_file_actions")
    func = getattr(legacy, "molecule_summary_text", None) if legacy is not None else None
    return func if callable(func) else _core_molecule_summary_text


class MainWindowFileTreeMixin:
    def _structure_set_registry(self) -> dict[str, StructureSet]:
        """Return the registry, including for lightweight test windows."""

        registry = getattr(self, "_structure_sets", None)
        if not isinstance(registry, dict):
            registry = {}
            self._structure_sets = registry
        return registry

    def _structure_set_for_tree_item(self, item: QtWidgets.QTreeWidgetItem | None) -> StructureSet | None:
        """Resolve the multi-structure set represented by a root or child item."""

        current = item
        while current is not None:
            set_id = str(current.data(0, STRUCTURE_SET_ROLE) or "")
            if set_id:
                candidate = self._structure_set_registry().get(set_id)
                return candidate if isinstance(candidate, StructureSet) else None
            current = current.parent()
        return None

    def _is_structure_set_root_item(self, item: QtWidgets.QTreeWidgetItem | None) -> bool:
        return bool(item is not None and item.data(0, STRUCTURE_SET_ROLE))

    def _add_editable_structure_set(self, structure_set: StructureSet, *, activate: bool = True) -> QtWidgets.QTreeWidgetItem:
        """Attach an in-memory editable set while retaining the normal molecule registry."""

        self._structure_set_registry()[structure_set.set_id] = structure_set
        self._assign_file_view_center(f"structure-set:{structure_set.set_id}", structure_set.molecules)
        root = QtWidgets.QTreeWidgetItem([structure_set.title])
        root.setData(0, STRUCTURE_SET_ROLE, structure_set.set_id)
        root.setToolTip(0, "編集可能な複数構造セット")
        self._set_tree_item_summary(root, f"Editable structure set: {structure_set.title}\nStructures: {len(structure_set.molecules)}", "editable_structure_set")
        indices = self._register_molecules_batch(structure_set.molecules)
        children: list[QtWidgets.QTreeWidgetItem] = []
        for ordinal, (index, molecule) in enumerate(zip(indices, structure_set.molecules), start=1):
            molecule.metadata["structure_set_id"] = structure_set.set_id
            molecule.metadata["structure_set_frame_index"] = ordinal
            title = f"Frame {ordinal}: {self._molecule_tree_title(molecule, molecule.name)}"
            child = QtWidgets.QTreeWidgetItem([title])
            child.setData(0, QtCore.Qt.UserRole, index)
            self._set_tree_item_base_title(child, title, molecule)
            self._set_tree_item_lazy_molecule_summary(child, molecule, "editable_structure_set_frame")
            children.append(child)
            self._mol_tree_items[id(molecule)] = child
        root.addChildren(children)
        root.setExpanded(True)
        if indices:
            root.setData(0, QtCore.Qt.UserRole, indices[-1])
        self.tree.addTopLevelItem(root)
        if activate and indices:
            self.tree.setCurrentItem(root)
            self._display_molecule_from_tree(structure_set.molecules[-1], reset_camera=True)
        return root

    def _refresh_editable_structure_set_tree(self, structure_set: StructureSet) -> None:
        """Rebuild only a mutable set's child rows after membership changes."""

        root = next((self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())
                     if self.tree.topLevelItem(i).data(0, STRUCTURE_SET_ROLE) == structure_set.set_id), None)
        if root is None:
            return
        while root.childCount():
            root.removeChild(root.child(0))
        indices = self._register_molecules_batch([m for m in structure_set.molecules if id(m) not in self._mol_tree_items])
        new_indices = {id(m): index for m, index in zip([m for m in structure_set.molecules if id(m) not in self._mol_tree_items], indices)}
        for ordinal, molecule in enumerate(structure_set.molecules, start=1):
            molecule.metadata["structure_set_id"] = structure_set.set_id
            molecule.metadata["structure_set_frame_index"] = ordinal
            index = new_indices.get(id(molecule))
            if index is None:
                try:
                    index = self.molecules.index(molecule)
                except ValueError:
                    continue
            title = f"Frame {ordinal}: {self._molecule_tree_title(molecule, molecule.name)}"
            child = QtWidgets.QTreeWidgetItem([title])
            child.setData(0, QtCore.Qt.UserRole, index)
            self._set_tree_item_base_title(child, title, molecule)
            self._set_tree_item_lazy_molecule_summary(child, molecule, "editable_structure_set_frame")
            root.addChild(child)
            self._mol_tree_items[id(molecule)] = child
        root.setData(0, QtCore.Qt.UserRole, self.molecules.index(structure_set.molecules[-1]) if structure_set.molecules else None)
        self._set_tree_item_summary(root, f"Editable structure set: {structure_set.title}\nStructures: {len(structure_set.molecules)}", "editable_structure_set")
    def _update_tree_for_molecule(self, mol: Molecule) -> None:
        """Refresh the visible tree label for an edited molecule.

        This method used to live in ``MainWindowViewStateMixin``.  The
        Preferences refactor in 1.2.75 removed the old view-state block and
        accidentally removed this non-Preferences helper with it.  Keep the
        responsibility with the file-tree mixin so edit/undo/redo paths can
        update modified markers without depending on Preferences UI code.
        """

        item = self._mol_tree_items.get(id(mol))
        if item is None:
            return
        mark = "*" if mol.modified else ""
        stored_title = str(item.data(0, TREE_TITLE_ROLE) or mol.metadata.get("tree_title_base") or "").strip()
        if stored_title:
            item.setText(0, f"{stored_title}{mark}")
            return
        kind = mol.metadata.get("tree_kind")
        item_kind = str(item.data(0, TREE_KIND_ROLE) or "")
        if item.parent() is None and item_kind in {"file", "crystal"}:
            file_path = str(mol.metadata.get("file_path") or mol.path or "")
            base = Path(file_path).name if file_path else (mol.name or "無題")
            item.setText(0, f"{base}{mark}")
        elif mol.source_format == "gaussian_log" and kind in {"gaussian_step", "gaussian_opt_step"}:
            item.setText(0, f"{self._gaussian_step_label(mol, int(mol.metadata.get('optimization_step') or 1))}{mark}")
        elif kind == "frame":
            base = self._molecule_tree_title(mol, mol.name)
            prefix = f"Frame {mol.metadata.get('frame_index', '')}: ".replace("Frame : ", "")
            item.setText(0, f"{prefix}{base}{mark}")
        else:
            base = self._molecule_tree_title(mol, mol.name)
            item.setText(0, f"{base}{mark}")

    def _tree_summary_cache_key_for_molecule(self, mol: Molecule) -> tuple[object, ...]:
        """Return a cheap invalidation key for cached molecule summaries.

        Molevia does not yet have a central model revision counter.  Use the
        fields that matter for the current summary text and include the
        modified flag so edit operations naturally invalidate the cache.
        """
        atoms = getattr(mol, "atoms", []) or []
        return (
            len(atoms),
            tuple(str(getattr(atom, "symbol", "")) for atom in atoms),
            molecule_bond_count(mol),
            bool(getattr(mol, "modified", False)),
            str(getattr(mol, "source_format", "") or ""),
            str(getattr(mol, "path", "") or ""),
            str(getattr(mol, "comment", "") or ""),
            str(getattr(mol, "name", "") or ""),
            str(mol.metadata.get("crystal_display_label") or ""),
            str(mol.metadata.get("crystal_component_count") or ""),
        )

    def _cached_molecule_summary_text(self, mol: Molecule) -> str:
        key = self._tree_summary_cache_key_for_molecule(mol)
        cache = mol.metadata.get("_molevia_tree_summary_cache")
        if isinstance(cache, dict) and cache.get("key") == key:
            text = str(cache.get("text") or "")
            perf_event("gui.file_actions.tree_summary.cache_hit", text_length=len(text))
            return text
        with perf_span(
            "gui.file_actions.tree_summary.molecule_summary_text",
            atom_count=molecule_atom_count(mol),
            bond_count=molecule_bond_count(mol),
            source_format=str(getattr(mol, "source_format", "") or ""),
        ):
            text = _legacy_molecule_summary_text()(mol)
        mol.metadata["_molevia_tree_summary_cache"] = {"key": key, "text": text}
        return text

    def _lightweight_molecule_summary(self, mol: Molecule, kind: str = "") -> str:
        title = str(getattr(mol, "name", "") or Path(str(getattr(mol, "path", "") or "")).name or "Molecule")
        source = str(getattr(mol, "source_format", "") or "").strip()
        atoms = molecule_atom_count(mol)
        bonds = molecule_bond_count(mol)
        lines = [title]
        details: list[str] = []
        if source:
            details.append(f"format={source}")
        if kind:
            details.append(f"kind={kind}")
        details.append(f"atoms={atoms}")
        details.append(f"bonds={bonds}")
        formula = str(mol.metadata.get("formula") or mol.metadata.get("chemical_formula") or "").strip()
        if formula:
            details.append(f"formula={formula}")
        energy = mol.metadata.get("latest_energy_hartree")
        if energy is not None:
            try:
                details.append(f"E={float(energy):.10f} Eh")
            except Exception:
                details.append(f"E={energy}")
        lines.append("; ".join(details))
        lines.append("詳細summaryは選択時に生成されます。")
        return "\n".join(lines).rstrip()

    def _lightweight_gaussian_summary(self, mol: Molecule, level: str = "step") -> str:
        md = mol.metadata
        lines: list[str] = []
        job_type = str(md.get("job_type") or "Gaussian job")
        if level == "job":
            lines.append(str(md.get("job_title") or self._gaussian_job_type_label(job_type)))
        else:
            if job_type == "IRC":
                label = f"IRC step {md.get('irc_step') or ''}".strip()
            elif job_type == "Scan":
                label = f"Scan step {md.get('optimization_step') or ''}".strip()
            else:
                label = f"Optimization step {md.get('optimization_step') or md.get('step_index') or ''}".strip()
            lines.append(label or self._gaussian_job_type_label(job_type))
        lines.append(f"job_type={job_type}")
        energy = md.get("latest_energy_hartree")
        if energy is not None:
            try:
                lines.append(f"E={float(energy):.10f} Eh")
            except Exception:
                lines.append(f"E={energy}")
        atoms = molecule_atom_count(mol)
        if atoms:
            lines.append(f"atoms={atoms}")
        lines.append("詳細summaryは選択時に生成されます。")
        return "\n".join(lines).rstrip()

    def _set_tree_item_summary(self, item: QtWidgets.QTreeWidgetItem, summary: str, kind: str = "") -> None:
        item.setData(0, SUMMARY_ROLE, summary or "")
        item.setData(0, TREE_KIND_ROLE, kind or "")
        item.setData(0, TREE_SUMMARY_LAZY_ROLE, "")

    def _set_tree_item_lazy_molecule_summary(self, item: QtWidgets.QTreeWidgetItem, mol: Molecule, kind: str = "") -> None:
        self._set_tree_item_summary(item, self._lightweight_molecule_summary(mol, kind), kind)
        item.setData(0, TREE_SUMMARY_LAZY_ROLE, "molecule")
        perf_event(
            "gui.file_actions.tree_summary.lazy_molecule_item",
            kind=str(kind or ""),
            atom_count=molecule_atom_count(mol),
            bond_count=molecule_bond_count(mol),
        )

    def _set_tree_item_lazy_gaussian_summary(self, item: QtWidgets.QTreeWidgetItem, mol: Molecule, *, kind: str, level: str) -> None:
        self._set_tree_item_summary(item, self._lightweight_gaussian_summary(mol, level), kind)
        item.setData(0, TREE_SUMMARY_LAZY_ROLE, f"gaussian:{level}")
        perf_event(
            "gui.file_actions.tree_summary.lazy_gaussian_item",
            kind=str(kind or ""),
            level=str(level or ""),
            atom_count=molecule_atom_count(mol),
        )

    def _resolve_tree_item_summary(self, item: Optional[QtWidgets.QTreeWidgetItem]) -> str:
        if item is None:
            return ""
        current = str(item.data(0, SUMMARY_ROLE) or "")
        lazy = str(item.data(0, TREE_SUMMARY_LAZY_ROLE) or "")
        if not lazy:
            return current
        idx = item.data(0, QtCore.Qt.UserRole)
        if idx is None:
            item.setData(0, TREE_SUMMARY_LAZY_ROLE, "")
            return current
        try:
            mol = self.molecules[int(idx)]
        except Exception:
            item.setData(0, TREE_SUMMARY_LAZY_ROLE, "")
            return current
        with perf_span("gui.file_actions.tree_summary.resolve_lazy", lazy=lazy, item_text=item.text(0)):
            if lazy == "molecule":
                summary = self._cached_molecule_summary_text(mol)
            elif lazy.startswith("gaussian:"):
                level = lazy.split(":", 1)[1] or "step"
                summary = self._gaussian_item_summary(mol, level)
            else:
                summary = current
        if summary:
            item.setData(0, SUMMARY_ROLE, summary)
        item.setData(0, TREE_SUMMARY_LAZY_ROLE, "")
        return str(item.data(0, SUMMARY_ROLE) or "")

    def _file_tree_population_threshold(self) -> int:
        """Return the item-count threshold where tree population becomes deferred.

        Large Gaussian logs can contain hundreds of geometry steps.  Building all
        child ``QTreeWidgetItem`` objects inside the loader result callback blocks
        the GUI thread even though the first structure can already be displayed.
        Keep small files synchronous for compatibility and defer only large lists.
        """

        return int(getattr(self, "_file_tree_population_chunk_threshold_value", 80) or 80)

    def _file_tree_population_chunk_size(self) -> int:
        return int(getattr(self, "_file_tree_population_chunk_size_value", 24) or 24)

    def _file_tree_population_budget_ms(self) -> int:
        return int(getattr(self, "_file_tree_population_chunk_budget_ms_value", 12) or 12)

    def _ensure_file_tree_population_state(self) -> None:
        if not hasattr(self, "_pending_file_tree_population_jobs"):
            self._pending_file_tree_population_jobs: list[dict[str, Any]] = []
        if not hasattr(self, "_file_tree_population_timer_pending"):
            self._file_tree_population_timer_pending = False

    def _add_tree_population_marker(self, parent: QtWidgets.QTreeWidgetItem, label: str, *, kind: str = "tree_population_pending") -> QtWidgets.QTreeWidgetItem:
        marker = QtWidgets.QTreeWidgetItem([label])
        marker.setData(0, QtCore.Qt.UserRole, None)
        marker.setData(0, TREE_POPULATION_ROLE, "pending")
        self._set_tree_item_summary(marker, "詳細tree項目をバックグラウンドで追加しています。", kind)
        parent.addChild(marker)
        return marker

    def _schedule_file_tree_population_job(self, job: dict[str, Any]) -> None:
        self._ensure_file_tree_population_state()
        context = current_ux_input()
        if context is not None:
            job["ux_input_context"] = context
            ux_input_visual_commit_requested(
                surface="file_tree_population_deferred",
                path=str(job.get("path") or ""),
                population_kind=str(job.get("kind") or ""),
                total_items=int(job.get("total_items") or 0),
            )
        self._pending_file_tree_population_jobs.append(job)
        perf_event(
            "gui.file_actions.tree_population.deferred",
            kind=str(job.get("kind") or ""),
            total_items=int(job.get("total_items") or 0),
            path=str(job.get("path") or ""),
        )
        ux_input_state_commit(
            surface="file_tree_population_scheduled",
            population_kind=str(job.get("kind") or ""),
            total_items=int(job.get("total_items") or 0),
        )
        self._schedule_next_file_tree_population_chunk()

    def _schedule_next_file_tree_population_chunk(self) -> None:
        self._ensure_file_tree_population_state()
        if self._file_tree_population_timer_pending or not self._pending_file_tree_population_jobs:
            return
        self._file_tree_population_timer_pending = True
        QtCore.QTimer.singleShot(0, self._run_pending_file_tree_population_chunk)

    def _run_pending_file_tree_population_chunk(self) -> None:
        self._ensure_file_tree_population_state()
        self._file_tree_population_timer_pending = False
        if not self._pending_file_tree_population_jobs:
            return
        timer = QtCore.QElapsedTimer()
        timer.start()
        budget_ms = max(1, self._file_tree_population_budget_ms())
        while self._pending_file_tree_population_jobs and timer.elapsed() < budget_ms:
            job = self._pending_file_tree_population_jobs[0]
            context = job.get("ux_input_context")
            with ux_input_context(context):
                done = self._run_file_tree_population_job_chunk(job)
            if done:
                self._pending_file_tree_population_jobs.pop(0)
                with ux_input_context(context):
                    ux_input_state_commit(
                        surface="file_tree_population_complete",
                        population_kind=str(job.get("kind") or ""),
                        total_items=int(job.get("total_items") or 0),
                    )
                    ux_input_visual_commit_done(
                        surface="file_tree_population_complete",
                        population_kind=str(job.get("kind") or ""),
                    )
                ux_input_settled_if_no_pending(context, surface="file_tree_population_complete")
            else:
                break
        if self._pending_file_tree_population_jobs:
            self._schedule_next_file_tree_population_chunk()

    def _run_file_tree_population_job_chunk(self, job: dict[str, Any]) -> bool:
        kind = str(job.get("kind") or "")
        if kind == "gaussian_steps":
            return self._run_gaussian_step_population_chunk(job)
        return True

    def _run_gaussian_step_population_chunk(self, job: dict[str, Any]) -> bool:
        parent = job.get("parent")
        registered = list(job.get("registered") or [])
        if not isinstance(parent, QtWidgets.QTreeWidgetItem) or not registered:
            return True
        next_index = int(job.get("next_index") or 0)
        chunk_size = max(1, self._file_tree_population_chunk_size())
        upper = min(len(registered), next_index + chunk_size)
        step_children: List[QtWidgets.QTreeWidgetItem] = []
        for offset in range(next_index, upper):
            idx, mol, ordinal = registered[offset]
            step_item = QtWidgets.QTreeWidgetItem([self._gaussian_step_label(mol, int(ordinal))])
            step_item.setData(0, QtCore.Qt.UserRole, int(idx))
            self._set_tree_item_lazy_gaussian_summary(step_item, mol, kind="gaussian_step", level="step")
            step_children.append(step_item)
            self._mol_tree_items[id(mol)] = step_item
        parent.addChildren(step_children)
        job["next_index"] = upper
        marker = job.get("marker")
        if isinstance(marker, QtWidgets.QTreeWidgetItem):
            if upper >= len(registered):
                parent.removeChild(marker)
            else:
                marker.setText(0, f"ステップを読み込み中... {upper}/{len(registered)}")
        perf_event(
            "gui.file_actions.tree_population.chunk",
            kind="gaussian_steps",
            added=upper - next_index,
            populated=upper,
            total=len(registered),
            path=str(job.get("path") or ""),
        )
        ux_input_state_commit(
            surface="file_tree_population_chunk_added",
            population_kind="gaussian_steps",
            added=upper - next_index,
            populated=upper,
            total=len(registered),
        )
        return upper >= len(registered)

    def _drain_pending_file_tree_population_for_tests(self) -> None:
        """Synchronously finish deferred tree population in unit tests."""

        self._ensure_file_tree_population_state()
        guard = 0
        while self._pending_file_tree_population_jobs and guard < 10000:
            guard += 1
            self._file_tree_population_timer_pending = False
            job = self._pending_file_tree_population_jobs[0]
            done = self._run_file_tree_population_job_chunk(job)
            if done:
                self._pending_file_tree_population_jobs.pop(0)
        if self._pending_file_tree_population_jobs:
            raise RuntimeError("file tree population did not drain")

    def _add_file_group(self, path: str, mols: List[Molecule], activate: bool = True) -> None:
        with startup_span("file_tree.add_file_group", path=str(path), molecule_count=len(mols), activate=activate):
            with perf_span("gui.file_actions.add_file_group", path=str(path), molecule_count=len(mols), activate=activate):
                return self._add_file_group_impl(path, mols, activate=activate)

    def _add_file_group_impl(self, path: str, mols: List[Molecule], activate: bool = True) -> None:
        with FileTreeMutationBatch(self, path=str(path), activate=activate) as batch:
            return self._add_file_group_batched_impl(path, mols, activate=activate, batch=batch)

    def _add_file_group_batched_impl(
        self,
        path: str,
        mols: List[Molecule],
        *,
        activate: bool,
        batch: FileTreeMutationBatch,
    ) -> None:
        file_path = str(path)
        file_name = Path(path).name
        node_creation_started = startup_timer()
        self._assign_file_view_center(file_path, mols)
        file_item = QtWidgets.QTreeWidgetItem([file_name])
        file_item.setData(0, QtCore.Qt.UserRole, None)
        file_item.setToolTip(0, file_path)
        self._file_tree_items[file_path] = file_item
        ux_input_state_commit(surface="file_tree_root_added", path=file_path, file_name=file_name)

        suffix = Path(path).suffix.lower()
        created_items: List[QtWidgets.QTreeWidgetItem] = []

        if mols and all(mol.source_format == "grrm17_log" for mol in mols):
            self._set_tree_item_summary(file_item, f"GRRM17: {file_name}\nRecords: {len(mols)}", "grrm17_file")
            registered_indices = self._register_molecules_batch(mols)
            children: List[QtWidgets.QTreeWidgetItem] = []
            for index, (registered_index, mol) in enumerate(zip(registered_indices, mols), start=1):
                mol.metadata.setdefault("file_path", file_path)
                grrm = mol.metadata.get("grrm17") or {}
                title = str(grrm.get("label") or f"Record {index}")
                child = QtWidgets.QTreeWidgetItem([title])
                child.setData(0, QtCore.Qt.UserRole, registered_index)
                self._set_tree_item_base_title(child, title, mol)
                self._set_tree_item_lazy_molecule_summary(child, mol, "grrm17_record")
                children.append(child)
                self._mol_tree_items[id(mol)] = child
                created_items.append(child)
            file_item.addChildren(children)
            file_item.setExpanded(True)
        elif suffix in {".xyz", ".sdf"} and len(mols) > 1:
            structure_set = StructureSet(title=file_name, molecules=list(mols), source_path=file_path)
            self._structure_set_registry()[structure_set.set_id] = structure_set
            file_item.setData(0, STRUCTURE_SET_ROLE, structure_set.set_id)
            self._set_tree_item_summary(file_item, f"File: {file_name}\nStructures: {len(mols)}", "file")
            registered_indices = self._register_molecules_batch(mols)
            frame_children: List[QtWidgets.QTreeWidgetItem] = []
            for i, (idx, mol) in enumerate(zip(registered_indices, mols), start=1):
                mol.metadata.setdefault("file_path", file_path)
                mol.metadata.setdefault("frame_index", i)
                title = self._molecule_tree_title(mol, f"Frame {i}")
                child_title = f"Frame {i}: {title}"
                child = QtWidgets.QTreeWidgetItem([child_title])
                child.setData(0, QtCore.Qt.UserRole, idx)
                self._set_tree_item_base_title(child, child_title, mol)
                self._set_tree_item_lazy_molecule_summary(child, mol, "frame")
                frame_children.append(child)
                self._mol_tree_items[id(mol)] = child
                created_items.append(child)
            file_item.addChildren(frame_children)
            file_item.setExpanded(True)
        elif suffix == ".cif" and len(mols) > 1:
            self._set_tree_item_summary(file_item, f"CIF: {file_name}\nData blocks: {len(mols)}", "crystal_file")
            registered_indices = self._register_molecules_batch(mols)
            block_children: List[QtWidgets.QTreeWidgetItem] = []
            for i, (idx, mol) in enumerate(zip(registered_indices, mols), start=1):
                mol.metadata.setdefault("file_path", file_path)
                mol.metadata.setdefault("cif_data_block_index", i)
                # Multiple data blocks in one CIF are independent crystal structures,
                # not animation frames.  Keep their camera centers independent so
                # panning one structure does not unexpectedly move the others.
                mol.metadata["view_center_key"] = f"file:{file_path}:cif-block:{i}"
                self._mark_view_center_key_index_dirty()
                center = self._compute_common_view_center([mol])
                if center is not None:
                    mol.metadata["view_center_xyz"] = center
                block_name = str(mol.metadata.get("cif_data_block_name") or mol.metadata.get("crystal_summary", {}).get("name") or mol.name)
                title = block_name.strip() or f"data block {i}"
                child_title = f"data_{i}: {title}"
                child = QtWidgets.QTreeWidgetItem([child_title])
                child.setData(0, QtCore.Qt.UserRole, idx)
                self._set_tree_item_base_title(child, child_title, mol)
                self._set_tree_item_lazy_molecule_summary(child, mol, "crystal")
                block_children.append(child)
                self._mol_tree_items[id(mol)] = child
                created_items.append(child)
            file_item.addChildren(block_children)
            file_item.setExpanded(True)
        elif suffix in {".log", ".out"}:
            file_summary = str((mols[0].metadata.get("file_summary") if mols else "") or f"File: {file_name}")
            self._set_tree_item_summary(file_item, file_summary, "gaussian_file")
            jobs: Dict[int, List[Molecule]] = {}
            for mol in mols:
                job_index = int(mol.metadata.get("job_index", 1))
                jobs.setdefault(job_index, []).append(mol)

            for job_index in sorted(jobs):
                job_mols = sorted(jobs[job_index], key=lambda m: int(m.metadata.get("optimization_step") or m.metadata.get("irc_step") or 0))
                if not job_mols:
                    continue
                representative = job_mols[-1]
                job_type = str(representative.metadata.get("job_type") or "エネルギー計算")
                job_item = QtWidgets.QTreeWidgetItem([self._gaussian_job_type_label(job_type)])
                final_idx: Optional[int] = None
                # Register all molecules before assigning job item data.
                registered_indices = self._register_molecules_batch(job_mols)
                registered: List[tuple[int, Molecule]] = list(zip(registered_indices, job_mols))
                final_idx = registered[-1][0] if registered else None
                if final_idx is not None:
                    job_item.setData(0, QtCore.Qt.UserRole, final_idx)
                self._set_tree_item_lazy_gaussian_summary(job_item, representative, kind="gaussian_job", level="job")
                file_item.addChild(job_item)
                created_items.append(job_item)

                if job_type in {"構造最適化", "IRC", "TD-DFT構造最適化", "Scan"} and len(registered) > 1:
                    threshold = self._file_tree_population_threshold()
                    if len(registered) > threshold:
                        marker = self._add_tree_population_marker(
                            job_item,
                            f"ステップを読み込み中... 0/{len(registered)}",
                            kind="gaussian_step_population_pending",
                        )
                        # The representative/final structure is immediately selectable through the
                        # job item, so first 3D display is not blocked by constructing hundreds of
                        # child tree nodes.  Concrete step items are appended in idle chunks.
                        self._mol_tree_items[id(representative)] = job_item
                        self._schedule_file_tree_population_job(
                            {
                                "kind": "gaussian_steps",
                                "path": file_path,
                                "parent": job_item,
                                "marker": marker,
                                "registered": [(idx, mol, ordinal) for ordinal, (idx, mol) in enumerate(registered, start=1)],
                                "next_index": 0,
                                "total_items": len(registered),
                            }
                        )
                        job_item.setExpanded(True)
                    else:
                        step_children: List[QtWidgets.QTreeWidgetItem] = []
                        for ordinal, (idx, mol) in enumerate(registered, start=1):
                            step_item = QtWidgets.QTreeWidgetItem([self._gaussian_step_label(mol, ordinal)])
                            step_item.setData(0, QtCore.Qt.UserRole, idx)
                            self._set_tree_item_lazy_gaussian_summary(step_item, mol, kind="gaussian_step", level="step")
                            step_children.append(step_item)
                            self._mol_tree_items[id(mol)] = step_item
                            created_items.append(step_item)
                        job_item.addChildren(step_children)
                        job_item.setExpanded(True)
                else:
                    # Single-point, frequency and TD-DFT jobs are represented by the job item.
                    self._mol_tree_items[id(representative)] = job_item

                if job_type == "振動数計算":
                    frequencies = representative.metadata.get("frequencies")
                    preview_modes = list(representative.metadata.get("frequency_preview_modes") or [])
                    if getattr(frequencies, "molevia_lazy_list", False):
                        if preview_modes:
                            for freq in preview_modes:
                                try:
                                    freq_idx = int(freq.get("index", 0))
                                    freq_value = float(freq.get("frequency"))
                                    freq_label = f"Freq.{freq_idx}: {freq_value:.4f}"
                                except Exception:
                                    freq_label = f"Freq.{len(created_items)}"
                                freq_item = QtWidgets.QTreeWidgetItem([freq_label])
                                if final_idx is not None:
                                    freq_item.setData(0, QtCore.Qt.UserRole, final_idx)
                                freq_item.setData(0, FREQUENCY_ROLE, freq)
                                self._set_tree_item_summary(freq_item, str(freq.get("summary") or ""), "gaussian_frequency_preview")
                                job_item.addChild(freq_item)
                            # Keep the initial tree concise: preview modes are shown as concrete
                            # selectable entries, while remaining modes are loaded from the spectrum
                            # dialogs/details on demand instead of adding a placeholder tree row.
                            job_item.setExpanded(True)
                        else:
                            freq_parent = QtWidgets.QTreeWidgetItem(["振動モード（詳細表示で読み込み）"])
                            freq_parent.setData(0, QtCore.Qt.UserRole, final_idx)
                            self._set_tree_item_summary(
                                freq_parent,
                                "振動モード一覧は詳細表示時に読み込みます。",
                                "gaussian_frequency_deferred",
                            )
                            job_item.addChild(freq_parent)
                    else:
                        frequencies = list(frequencies or [])
                        for freq in frequencies:
                            try:
                                freq_idx = int(freq.get("index", 0))
                                freq_value = float(freq.get("frequency"))
                                freq_label = f"Freq.{freq_idx}: {freq_value:.4f}"
                            except Exception:
                                freq_label = f"Freq.{len(created_items)}"
                            freq_item = QtWidgets.QTreeWidgetItem([freq_label])
                            if final_idx is not None:
                                freq_item.setData(0, QtCore.Qt.UserRole, final_idx)
                            freq_item.setData(0, FREQUENCY_ROLE, freq)
                            self._set_tree_item_summary(freq_item, str(freq.get("summary") or ""), "gaussian_frequency")
                            job_item.addChild(freq_item)
                        if frequencies:
                            job_item.setExpanded(True)

                td_states = representative.metadata.get("td_states")
                if getattr(td_states, "molevia_lazy_list", False):
                    td_parent = QtWidgets.QTreeWidgetItem(["TD-DFT励起状態"])
                    td_parent.setData(0, QtCore.Qt.UserRole, None)
                    self._set_tree_item_summary(
                        td_parent,
                        "TD-DFT励起状態一覧は詳細表示時に読み込みます。",
                        "gaussian_td_states_deferred",
                    )
                    job_item.addChild(td_parent)
                else:
                    td_states = list(td_states or [])
                    if td_states:
                        td_parent = QtWidgets.QTreeWidgetItem(["TD-DFT励起状態"])
                        td_parent.setData(0, QtCore.Qt.UserRole, None)
                        self._set_tree_item_summary(td_parent, str(representative.metadata.get("td_states_summary") or ""), "gaussian_td_states")
                        job_item.addChild(td_parent)
                        for state in td_states:
                            try:
                                state_label = (
                                    f"State {int(state.get('index', 0))}: "
                                    f"{float(state.get('energy_ev')):.4f} eV, "
                                    f"f={float(state.get('oscillator_strength')):.4f}"
                                )
                            except Exception:
                                state_label = str(state.get("line") or "TD state")
                            state_item = QtWidgets.QTreeWidgetItem([state_label])
                            if final_idx is not None:
                                state_item.setData(0, QtCore.Qt.UserRole, final_idx)
                            state_item.setData(0, TD_STATE_ROLE, state)
                            self._set_tree_item_summary(state_item, self._gaussian_state_summary(state), "gaussian_td_state")
                            td_parent.addChild(state_item)
                        td_parent.setExpanded(True)
                        job_item.setExpanded(True)

            file_item.setExpanded(True)
        else:
            mol = mols[0]
            idx = self._register_molecule(mol)
            mol.metadata.setdefault("file_path", file_path)
            # Keep the first-level tree label equal to the actual file name for
            # every supported extension.  Molecule comments/titles are still
            # available in the summary pane, but they must not replace the file
            # root label because that makes formats such as FCHK hard to identify
            # in the loaded-file list.
            file_item.setText(0, file_name)
            file_item.setData(0, QtCore.Qt.UserRole, idx)
            self._set_tree_item_base_title(file_item, file_name, mol)
            self._set_tree_item_lazy_molecule_summary(file_item, mol, "crystal" if mol.metadata.get("crystal_view") else "file")
            self._mol_tree_items[id(mol)] = file_item
            created_items.append(file_item)

        batch.attach_root(file_item)
        startup_mark(
            "document_available",
            path=file_path,
            molecule_count=len(mols),
            created_item_count=len(created_items),
        )

        if created_items and file_item.data(0, QtCore.Qt.UserRole) is None:
            for candidate in reversed(created_items):
                default_idx = candidate.data(0, QtCore.Qt.UserRole)
                if default_idx is not None:
                    file_item.setData(0, QtCore.Qt.UserRole, default_idx)
                    break

        startup_duration(
            "file_tree.create_nodes",
            node_creation_started,
            path=file_path,
            suffix=suffix,
            molecule_count=len(mols),
            created_item_count=len(created_items),
        )

        if activate and created_items:
            # Select the top-level file item after opening, but suppress the
            # currentItemChanged handler for this programmatic activation.
            # The handler would otherwise display the representative molecule
            # once with reset_camera=False, immediately followed by the explicit
            # reset_camera=True display below.  That duplicate display showed up
            # in 1.1.97/1.1.98 performance traces as a major file-open bottleneck.
            initial_selection_started = startup_timer()
            blocker = QtCore.QSignalBlocker(self.tree)
            try:
                self.tree.setCurrentItem(file_item)
            finally:
                del blocker
            startup_duration(
                "file_tree.initial_selection", initial_selection_started, path=file_path, created_item_count=len(created_items)
            )
            idx = created_items[-1].data(0, QtCore.Qt.UserRole)
            first_visible_input_id = ""
            if idx is not None:
                perf_event(
                    "gui.file_actions.file_group_activation",
                    activation_source="add_file_group",
                    suppressed_tree_signal=True,
                    reset_camera=True,
                    path=file_path,
                    molecule_index=int(idx),
                )
                parent_context = current_ux_input()
                parent_input_id = str(getattr(parent_context, "input_id", "") or "")
                with ux_input_transaction(
                    "file_open_first_structure_visible",
                    input_name=file_name,
                    input_category="discrete",
                    input_subtype="first_structure_visible",
                    parent_input_id=parent_input_id,
                    path=file_path,
                    molecule_index=int(idx),
                ) as first_visible_context:
                    first_visible_input_id = first_visible_context.input_id
                    ux_input_accepted(surface="file_tree_first_item_ready", path=file_path)
                    ux_input_first_feedback(surface="first_structure_display_start", path=file_path)
                    selection_callback_started = startup_timer()
                    self._display_molecule_from_tree(self.molecules[int(idx)], reset_camera=True)
                    startup_duration(
                        "file_tree.selection_callbacks",
                        selection_callback_started,
                        path=file_path,
                        molecule_index=int(idx),
                        reset_camera=True,
                    )
                    ux_input_state_commit(
                        surface="first_structure_visible",
                        path=file_path,
                        molecule_index=int(idx),
                        reset_camera=True,
                    )
                ux_input_update_metadata(first_structure_visible_input_id=first_visible_input_id)
                ux_input_state_commit(
                    surface="file_open_first_structure_visible_linked",
                    path=file_path,
                    molecule_index=int(idx),
                    first_visible_input_id=first_visible_input_id,
                    reset_camera=True,
                )
            ux_input_state_commit(
                surface="file_open_full_tree_population_synchronous"
                if not getattr(self, "_pending_file_tree_population_jobs", [])
                else "file_open_full_tree_population_deferred",
                path=file_path,
                created_tree_items=len(created_items),
            )
            schedule_file_open_post_first_visible_stage(
                self,
                file_item,
                file_path,
                update_coordinate=True,
            )

    def _drain_pending_file_open_post_first_visible_stages_for_tests(self) -> None:
        drain_file_open_post_first_visible_stages_for_tests(self)
