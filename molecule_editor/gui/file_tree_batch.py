from __future__ import annotations

"""Transactional batching for file-tree/document insertion.

A complete file hierarchy is built while detached from ``QTreeWidget`` and is
attached once at commit time.  The transaction also suppresses tree signals and
viewport updates, and restores the pre-insertion state if node construction
fails part way through.
"""

from dataclasses import dataclass
from typing import Any, Optional

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.performance import perf_event, perf_span
from molecule_editor.core.startup_trace import startup_span


@dataclass(frozen=True)
class _BatchSnapshot:
    molecule_count: int
    top_level_count: int
    mol_tree_items: dict[int, QtWidgets.QTreeWidgetItem]
    file_tree_items: dict[str, QtWidgets.QTreeWidgetItem]
    undo: dict[int, list[Any]]
    redo: dict[int, list[Any]]
    pending_population_count: int
    pending_post_visible_count: int
    current_item: Optional[QtWidgets.QTreeWidgetItem]


class FileTreeMutationBatch:
    """Batch one file-group insertion and roll it back on failure."""

    def __init__(self, owner: Any, *, path: str, activate: bool) -> None:
        self.owner = owner
        self.path = str(path or "")
        self.activate = bool(activate)
        self.tree: QtWidgets.QTreeWidget = owner.tree
        self._signal_blocker: Optional[QtCore.QSignalBlocker] = None
        self._updates_enabled = True
        self._sorting_enabled = False
        self._attached_root: Optional[QtWidgets.QTreeWidgetItem] = None
        self._snapshot: Optional[_BatchSnapshot] = None

    def __enter__(self) -> "FileTreeMutationBatch":
        pending_population = list(getattr(self.owner, "_pending_file_tree_population_jobs", []) or [])
        pending_post_visible = list(getattr(self.owner, "_pending_file_open_post_visible_stages", []) or [])
        self._snapshot = _BatchSnapshot(
            molecule_count=len(getattr(self.owner, "molecules", [])),
            top_level_count=self.tree.topLevelItemCount(),
            mol_tree_items=dict(getattr(self.owner, "_mol_tree_items", {}) or {}),
            file_tree_items=dict(getattr(self.owner, "_file_tree_items", {}) or {}),
            undo=dict(getattr(self.owner, "_undo", {}) or {}),
            redo=dict(getattr(self.owner, "_redo", {}) or {}),
            pending_population_count=len(pending_population),
            pending_post_visible_count=len(pending_post_visible),
            current_item=self.tree.currentItem(),
        )
        self._updates_enabled = bool(self.tree.updatesEnabled())
        self._sorting_enabled = bool(self.tree.isSortingEnabled())
        self._signal_blocker = QtCore.QSignalBlocker(self.tree)
        self.tree.setUpdatesEnabled(False)
        if self._sorting_enabled:
            self.tree.setSortingEnabled(False)
        perf_event("gui.file_tree.batch.begin", path=self.path, activate=self.activate)
        return self

    def attach_root(self, root: QtWidgets.QTreeWidgetItem) -> None:
        """Attach a fully-built detached hierarchy in one model operation."""

        if self._attached_root is not None:
            raise RuntimeError("file-tree batch already has an attached root")
        with startup_span("file_tree.batch_attach", path=self.path, child_count=root.childCount()):
            with perf_span("gui.file_tree.batch.attach_root", path=self.path, child_count=root.childCount()):
                self.tree.addTopLevelItem(root)
        self._attached_root = root

    def __exit__(self, exc_type, exc, traceback) -> bool:  # noqa: ANN001
        try:
            if exc_type is not None:
                self._rollback()
            else:
                perf_event(
                    "gui.file_tree.batch.commit",
                    path=self.path,
                    molecule_count=max(0, len(getattr(self.owner, "molecules", [])) - self._snapshot.molecule_count),
                    root_attached=self._attached_root is not None,
                )
        finally:
            if self._sorting_enabled:
                self.tree.setSortingEnabled(True)
            self._signal_blocker = None
            self.tree.setUpdatesEnabled(self._updates_enabled)
            if self._updates_enabled:
                self.tree.viewport().update()
        return False

    def _rollback(self) -> None:
        snapshot = self._snapshot
        if snapshot is None:
            return
        with startup_span("file_tree.batch_rollback", path=self.path):
            while self.tree.topLevelItemCount() > snapshot.top_level_count:
                item = self.tree.takeTopLevelItem(self.tree.topLevelItemCount() - 1)
                del item
            molecules = getattr(self.owner, "molecules", None)
            if isinstance(molecules, list):
                del molecules[snapshot.molecule_count :]
            self.owner._mol_tree_items = dict(snapshot.mol_tree_items)
            self.owner._file_tree_items = dict(snapshot.file_tree_items)
            self.owner._undo = dict(snapshot.undo)
            self.owner._redo = dict(snapshot.redo)
            pending_population = getattr(self.owner, "_pending_file_tree_population_jobs", None)
            if isinstance(pending_population, list):
                del pending_population[snapshot.pending_population_count :]
            pending_post_visible = getattr(self.owner, "_pending_file_open_post_visible_stages", None)
            if isinstance(pending_post_visible, list):
                del pending_post_visible[snapshot.pending_post_visible_count :]
            mark_dirty = getattr(self.owner, "_mark_view_center_key_index_dirty", None)
            if callable(mark_dirty):
                mark_dirty()
            if snapshot.current_item is not None:
                try:
                    self.tree.setCurrentItem(snapshot.current_item)
                except RuntimeError:
                    pass
            perf_event("gui.file_tree.batch.rollback", path=self.path)
