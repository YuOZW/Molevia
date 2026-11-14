from __future__ import annotations

from typing import Optional

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.core.models import Molecule
from molecule_editor.core.ux_responsiveness import (
    UxInputContext,
    ux_input_accepted,
    ux_input_backlog_depth,
    ux_input_begin,
    ux_input_blocked,
    ux_input_coalesced,
    ux_input_context,
    ux_input_first_feedback,
    ux_input_context_from_metadata,
    ux_input_settled_if_no_pending,
    ux_input_state_commit,
    ux_input_update_metadata,
    ux_input_visual_commit_done,
    ux_input_visual_commit_requested,
    current_ux_input,
    current_ux_input_metadata,
)
from molecule_editor.gui.main_window_constants import FREQUENCY_ROLE, GAUSSIAN_FREQUENCY_TREE_KINDS, TREE_KIND_ROLE


class MainWindowTreeSelectionMixin:
    def _initialize_tree_selection_coalescing(self) -> None:
        """Prepare debounce state for high-speed tree keyboard navigation."""
        self._tree_selection_coalesce_delay_ms = 40
        self._tree_deferred_side_text_delay_ms = 80
        self._tree_key_autorepeat_active = False
        self._tree_mouse_selection_active = False
        self._tree_pending_display_item: Optional[QtWidgets.QTreeWidgetItem] = None
        self._tree_pending_display_molecule: Optional[Molecule] = None
        self._tree_pending_display_kind = ""
        self._tree_pending_display_count = 0
        self._tree_last_committed_item: Optional[QtWidgets.QTreeWidgetItem] = None
        self._tree_last_committed_molecule_id = 0
        self._tree_navigation_burst_context: Optional[UxInputContext] = None
        self._tree_navigation_burst_sequence = 0
        self._tree_navigation_burst_key_count = 0
        self._tree_selection_coalesce_timer = QtCore.QTimer(self)
        self._tree_selection_coalesce_timer.setSingleShot(True)
        self._tree_selection_coalesce_timer.timeout.connect(self._flush_coalesced_tree_selection)
        self._tree_deferred_side_text_timer = QtCore.QTimer(self)
        self._tree_deferred_side_text_timer.setSingleShot(True)
        self._tree_deferred_side_text_timer.timeout.connect(self._flush_deferred_tree_side_text_refresh)
        self._tree_deferred_side_text_item: Optional[QtWidgets.QTreeWidgetItem] = None
        self._tree_deferred_side_text_molecule: Optional[Molecule] = None
        self._tree_deferred_side_text_input_metadata = None

    def _tree_selection_navigation_keys(self) -> set[int]:
        return {
            int(QtCore.Qt.Key.Key_Up),
            int(QtCore.Qt.Key.Key_Down),
            int(QtCore.Qt.Key.Key_PageUp),
            int(QtCore.Qt.Key.Key_PageDown),
            int(QtCore.Qt.Key.Key_Home),
            int(QtCore.Qt.Key.Key_End),
        }

    def _tree_selection_accept_keys(self) -> set[int]:
        return {
            int(QtCore.Qt.Key.Key_Return),
            int(QtCore.Qt.Key.Key_Enter),
            int(QtCore.Qt.Key.Key_Space),
        }

    def _current_tree_navigation_context(self) -> Optional[UxInputContext]:
        return getattr(self, "_tree_navigation_burst_context", None)

    def _current_tree_navigation_burst_id(self) -> str:
        context = self._current_tree_navigation_context()
        if context is not None:
            return str(getattr(context, "burst_id", "") or context.metadata.get("gesture_id") or "")
        return ""

    def _begin_or_update_tree_navigation_burst(self, event: QtGui.QKeyEvent) -> None:
        context = self._current_tree_navigation_context()
        if context is None or context.settled:
            self._tree_navigation_burst_sequence += 1
            self._tree_navigation_burst_key_count = 0
            context = ux_input_begin(
                "tree_navigation",
                input_name="KeyRepeat",
                burst_id=f"tree_burst_{int(self._tree_navigation_burst_sequence):06d}",
                input_category="continuous",
                input_subtype="tree_key_repeat_burst",
                gesture_id=f"tree_burst_{int(self._tree_navigation_burst_sequence):06d}",
                key=int(event.key()),
                auto_repeat=True,
                tree_keypress_count=0,
                commit_input_id="",
                source="MainWindowTreeSelectionMixin",
            )
            self._tree_navigation_burst_context = context
            with ux_input_context(context):
                ux_input_accepted(surface="tree_key_repeat")
                ux_input_first_feedback(surface="tree_highlight")
        else:
            with ux_input_context(context):
                ux_input_coalesced(1, queue="tree_key_repeat")
        self._tree_navigation_burst_key_count += 1
        with ux_input_context(context):
            ux_input_update_metadata(tree_keypress_count=int(self._tree_navigation_burst_key_count))
            ux_input_backlog_depth(
                max(1, int(getattr(self, "_tree_pending_display_count", 0)) + 1),
                queue="tree_selection",
                key_count=int(self._tree_navigation_burst_key_count),
            )

    def _finish_tree_navigation_burst(self, reason: str = "key_release") -> None:
        context = self._current_tree_navigation_context()
        self._tree_navigation_burst_context = None
        self._tree_navigation_burst_key_count = 0
        ux_input_settled_if_no_pending(context, surface="tree_navigation_burst", reason=reason)

    def _cancel_coalesced_tree_selection(self) -> None:
        timer = getattr(self, "_tree_selection_coalesce_timer", None)
        if timer is not None and timer.isActive():
            timer.stop()
        self._tree_pending_display_item = None
        self._tree_pending_display_molecule = None
        self._tree_pending_display_kind = ""
        self._tree_pending_display_count = 0

    def _queue_tree_selection_display(
        self,
        item: QtWidgets.QTreeWidgetItem,
        mol: Molecule,
        kind: str,
    ) -> None:
        previous_item = getattr(self, "_tree_pending_display_item", None)
        self._tree_pending_display_item = item
        self._tree_pending_display_molecule = mol
        self._tree_pending_display_kind = kind
        self._tree_pending_display_count = int(getattr(self, "_tree_pending_display_count", 0)) + 1
        context = self._current_tree_navigation_context()
        if context is not None:
            with ux_input_context(context):
                if previous_item is not None and previous_item is not item:
                    ux_input_coalesced(1, queue="tree_selection", surface="pending_tree_item_replaced")
                ux_input_backlog_depth(int(self._tree_pending_display_count), queue="tree_selection")
        timer = self._tree_selection_coalesce_timer
        if timer.isActive():
            timer.stop()
        if bool(getattr(self, "_tree_key_autorepeat_active", False)) and not bool(
            getattr(self, "_tree_mouse_selection_active", False)
        ):
            # 1.1.141: keep key-repeat navigation highlight-only.  The final
            # selected item is flushed on KeyRelease/Enter/mouse commit, so CIF
            # or Gaussian lazy payloads for intermediate items are not resolved
            # while the user is still holding the navigation key.
            with ux_input_context(context):
                ux_input_coalesced(1, queue="tree_selection", surface="highlight_only_key_repeat")
            return
        timer.start(int(self._tree_selection_coalesce_delay_ms))

    def _should_defer_tree_selection_display(self, item: QtWidgets.QTreeWidgetItem, kind: str) -> bool:
        del item, kind
        return bool(getattr(self, "_tree_key_autorepeat_active", False)) and not bool(
            getattr(self, "_tree_mouse_selection_active", False)
        )

    def _flush_coalesced_tree_selection(self) -> None:
        item = getattr(self, "_tree_pending_display_item", None)
        mol = getattr(self, "_tree_pending_display_molecule", None)
        kind = str(getattr(self, "_tree_pending_display_kind", "") or "")
        context = self._current_tree_navigation_context()
        if context is not None and bool(getattr(self, "_tree_key_autorepeat_active", False)) and not bool(
            getattr(self, "_tree_mouse_selection_active", False)
        ):
            with ux_input_context(context):
                ux_input_coalesced(1, queue="tree_selection", surface="flush_deferred_until_key_release")
                ux_input_backlog_depth(int(getattr(self, "_tree_pending_display_count", 0) or 1), queue="tree_selection")
            timer = getattr(self, "_tree_selection_coalesce_timer", None)
            if timer is not None and not timer.isActive():
                timer.start(int(self._tree_selection_coalesce_delay_ms))
            return
        defer_side_text = context is not None
        self._cancel_coalesced_tree_selection()
        if item is None or mol is None:
            return
        tree = getattr(self, "tree", None)
        if tree is not None and hasattr(tree, "currentItem") and tree.currentItem() is not item:
            if context is not None:
                with ux_input_context(context):
                    ux_input_blocked(reason="tree_pending_item_not_current", surface="tree_selection")
            return
        last_item = getattr(self, "_tree_last_committed_item", None)
        last_molecule_id = int(getattr(self, "_tree_last_committed_molecule_id", 0) or 0)
        if last_item is item and last_molecule_id == id(mol):
            ux_input_settled_if_no_pending(context, surface="tree_selection", reason="duplicate_flush_skipped")
            return
        if context is not None:
            self._apply_tree_selection_final_commit(item, mol, kind, context, defer_side_text=defer_side_text)
        else:
            self._apply_tree_selection_display(item, mol, kind, defer_side_text=defer_side_text)
        self._tree_last_committed_item = item
        self._tree_last_committed_molecule_id = id(mol)

    def _on_tree_current_item_changed(self, current, previous) -> None:  # noqa: ANN001
        del previous
        if current is None:
            return
        index = current.data(0, QtCore.Qt.ItemDataRole.UserRole)
        if index is None:
            return
        try:
            mol = self.molecules[int(index)]
        except (IndexError, TypeError, ValueError):
            return
        kind = str(current.data(0, TREE_KIND_ROLE) or "")
        if self._should_defer_tree_selection_display(current, kind):
            self._queue_tree_selection_display(current, mol, kind)
            return
        self._cancel_coalesced_tree_selection()
        self._apply_tree_selection_display(current, mol, kind)
        self._tree_last_committed_item = current
        self._tree_last_committed_molecule_id = id(mol)

    def _apply_tree_selection_final_commit(
        self,
        item: QtWidgets.QTreeWidgetItem,
        mol: Molecule,
        kind: str,
        burst_context: UxInputContext,
        *,
        defer_side_text: bool = False,
    ) -> None:
        """Trace the final tree selection display as a commit-after-burst transaction.

        The actual UI behavior is unchanged: the selected item is still flushed
        immediately by the existing display path.  Only the measurement context
        is split so the key-repeat burst duration is not confused with the final
        3D/side-panel commit latency.
        """

        burst_id = str(getattr(burst_context, "burst_id", "") or burst_context.metadata.get("gesture_id") or "")
        keypress_count = int(getattr(self, "_tree_navigation_burst_key_count", 0) or burst_context.metadata.get("tree_keypress_count") or 0)
        commit_context = ux_input_begin(
            "tree_navigation_final_commit",
            input_name="FinalSelection",
            burst_id=burst_id,
            input_category="commit_after_burst",
            input_subtype="tree_key_release_final_commit",
            gesture_id=burst_id,
            parent_input_id=burst_context.input_id,
            tree_keypress_count=keypress_count,
            source="MainWindowTreeSelectionMixin",
        )
        with ux_input_context(burst_context):
            ux_input_update_metadata(commit_input_id=commit_context.input_id)
            ux_input_state_commit(
                surface="tree_key_repeat_burst_final_commit_linked",
                item_title=item.text(0),
                commit_input_id=commit_context.input_id,
                tree_keypress_count=keypress_count,
            )
        with ux_input_context(commit_context):
            ux_input_accepted(surface="tree_final_commit")
            ux_input_first_feedback(surface="tree_final_commit")
            self._apply_tree_selection_display(item, mol, kind, defer_side_text=defer_side_text)
            ux_input_state_commit(
                surface="tree_selection_display",
                item_title=item.text(0),
                parent_input_id=burst_context.input_id,
                tree_keypress_count=keypress_count,
            )
            ux_input_settled_if_no_pending(
                commit_context,
                surface="tree_selection_display",
                reason="tree_final_commit_complete",
            )

    def _schedule_deferred_tree_side_text_refresh(
        self,
        current: QtWidgets.QTreeWidgetItem,
        mol: Molecule,
    ) -> None:
        already_pending = getattr(self, "_tree_deferred_side_text_item", None) is not None
        self._tree_deferred_side_text_item = current
        self._tree_deferred_side_text_molecule = mol
        self._tree_deferred_side_text_input_metadata = current_ux_input_metadata()
        if not already_pending:
            ux_input_visual_commit_requested(surface="tree_side_panel", reason="tree_navigation_deferred_side_text")
        else:
            ux_input_coalesced(1, queue="tree_side_panel_refresh")
        ux_input_backlog_depth(1, queue="tree_side_panel_refresh")
        timer = self._tree_deferred_side_text_timer
        if timer.isActive():
            timer.stop()
        timer.start(int(self._tree_deferred_side_text_delay_ms))

    def _flush_deferred_tree_side_text_refresh(self) -> None:
        current = getattr(self, "_tree_deferred_side_text_item", None)
        mol = getattr(self, "_tree_deferred_side_text_molecule", None)
        metadata = getattr(self, "_tree_deferred_side_text_input_metadata", None)
        self._tree_deferred_side_text_item = None
        self._tree_deferred_side_text_molecule = None
        self._tree_deferred_side_text_input_metadata = None
        if current is None:
            return
        tree = getattr(self, "tree", None)
        with ux_input_context_from_metadata(metadata):
            if tree is not None and hasattr(tree, "currentItem") and tree.currentItem() is not current:
                ux_input_blocked(reason="tree_side_panel_item_not_current", surface="tree_side_panel")
                ux_input_visual_commit_done(surface="tree_side_panel", reason="stale_deferred_side_text")
                ux_input_settled_if_no_pending(current_ux_input(), surface="tree_side_panel", reason="stale_deferred_side_text")
                return
            self._refresh_side_texts(force_immediate=True)
            if mol is not None:
                self._sync_energy_plot_selection(mol)
            ux_input_state_commit(surface="tree_side_panel", item_title=current.text(0))
            ux_input_visual_commit_done(surface="tree_side_panel", reason="tree_deferred_side_text_complete")
            ux_input_settled_if_no_pending(current_ux_input(), surface="tree_side_panel", reason="tree_deferred_side_text_complete")

    def _apply_tree_selection_display(
        self,
        current: QtWidgets.QTreeWidgetItem,
        mol: Molecule,
        kind: str,
        *,
        defer_side_text: bool = False,
    ) -> None:
        if kind not in GAUSSIAN_FREQUENCY_TREE_KINDS:
            self._stop_frequency_animation(restore=True)
        self._display_molecule_from_tree(mol, reset_camera=False)
        if self._animation_timer.isActive() and self._animation_molecules:
            try:
                self._animation_index = self._animation_molecules.index(mol)
            except ValueError:
                # Let the user inspect other tree items while an animation is
                # running.  The next timer tick will continue the animation
                # sequence from its previous cursor.
                pass
        self._apply_current_force_arrows()
        self._apply_current_dipole_arrow()
        (getattr(self, "_request_tool_area_update", self._update_tool_area))(current)
        if defer_side_text:
            self._schedule_deferred_tree_side_text_refresh(current, mol)
        else:
            self._refresh_side_texts()
            self._sync_energy_plot_selection(mol)

        if kind in GAUSSIAN_FREQUENCY_TREE_KINDS:
            freq = current.data(0, FREQUENCY_ROLE)
            if isinstance(freq, dict):
                self._start_frequency_animation(mol, freq)

    def _is_tree_navigation_event_target(self, watched: QtCore.QObject) -> bool:
        tree = getattr(self, "tree", None)
        if tree is None:
            return False
        if watched is tree:
            return True
        try:
            return watched is tree.viewport()
        except RuntimeError:
            return False

    def _handle_tree_selection_navigation_event(self, watched: QtCore.QObject, event: QtCore.QEvent) -> None:
        if not self._is_tree_navigation_event_target(watched):
            return
        event_type = event.type()
        if event_type == QtCore.QEvent.Type.MouseButtonPress:
            self._tree_mouse_selection_active = True
            self._tree_key_autorepeat_active = False
            self._cancel_coalesced_tree_selection()
            self._finish_tree_navigation_burst(reason="mouse_selection")
            return
        if event_type == QtCore.QEvent.Type.MouseButtonRelease:
            self._tree_mouse_selection_active = False
            self._flush_coalesced_tree_selection()
            return
        if event_type == QtCore.QEvent.Type.KeyPress and isinstance(event, QtGui.QKeyEvent):
            key = int(event.key())
            if key in self._tree_selection_accept_keys():
                self._tree_key_autorepeat_active = False
                self._flush_coalesced_tree_selection()
                self._finish_tree_navigation_burst(reason="accept_key")
                return
            if key in self._tree_selection_navigation_keys():
                self._tree_key_autorepeat_active = bool(event.isAutoRepeat())
                if event.isAutoRepeat():
                    self._begin_or_update_tree_navigation_burst(event)
            return
        if event_type == QtCore.QEvent.Type.KeyRelease and isinstance(event, QtGui.QKeyEvent):
            key = int(event.key())
            if key in self._tree_selection_navigation_keys() or key in self._tree_selection_accept_keys():
                self._tree_key_autorepeat_active = False
                self._flush_coalesced_tree_selection()
                self._finish_tree_navigation_burst(reason="key_release")
