from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.config.constants import ATOM_LABEL_MODE_LABELS, BOND_ORDER_DISPLAY_MODE_LABELS, BOND_ORDER_DISPLAY_MODES, CAMERA_PROJECTION_MODES, CRYSTAL_COMPARISON_SUFFIX, DEFAULT_CRYSTAL_CAMERA_PROJECTION, DEFAULT_MOLECULE_CAMERA_PROJECTION, COLOR_MODE_LABELS, COLOR_MODES, DISPLAY_MODE_LABELS, DISPLAY_MODES, EXPORT_IMAGE_SCALE_DEFAULT, EXPORT_IMAGE_SCALE_MAX, SAVE_STRUCTURE_FILTER, STYLE_MODE_LABELS, STYLE_MODES, SUPPORTED_STRUCTURE_FILTER
from molecule_editor.core.bonds import infer_bonds
from molecule_editor.core.documents import DocumentCapabilities, DocumentEditError, DocumentKind, annotate_document_kind, capabilities_for_molecule, document_kind_for_molecule, document_label, is_crystal_document, require_geometry_editable
from molecule_editor.core.document_io import documents_to_molecules, read_structure_documents
from molecule_editor.core.preferences import FileLoadingPreferences
from molecule_editor.core.preferences_runtime import document_load_options_from_preferences
from molecule_editor.core.molecule_io import molecule_summary_text, molecule_to_xyz_text, save_structure_file, update_molecule_from_xyz_text
from molecule_editor.core.models import Atom, Bond, Molecule, bond_effective_valence_order, normalize_bond_order
from molecule_editor.core.frame_topology import iter_molecule_positions, molecule_atom_count, molecule_bond_count
from molecule_editor.core.performance import flush_perf_summary, perf_event, perf_span, perf_trace_paths
from molecule_editor.core.startup_trace import startup_span
from molecule_editor.core.ux_responsiveness import current_ux_input, ux_input_accepted, ux_input_coalesced, ux_input_dropped, ux_input_first_feedback, ux_input_settled, ux_input_state_commit, ux_input_transaction
from molecule_editor.gui.message_boxes import safe_warning
from molecule_editor.gui.cif_lazy_selection import handle_lazy_cif_block_before_tree_display
from molecule_editor.gui.camera_transition import CameraTransitionPlan, build_camera_transition_plan
from molecule_editor.gui.main_window_constants import FREQUENCY_ROLE, GAUSSIAN_JOB_TYPE_LABELS, PERIODIC_TABLE_POSITIONS, SUMMARY_ROLE, TD_STATE_ROLE, TREE_KIND_ROLE, TREE_SUMMARY_LAZY_ROLE, TREE_TITLE_ROLE, Snapshot
from molecule_editor.gui.file_loading_progress import begin_file_loading_progress, ensure_file_loading_cancel_button, hide_file_loading_cancel_button, hide_file_loading_progress, mark_file_loading_cancel_requested, show_file_open_loading_feedback, update_file_loading_progress, update_file_loading_phase
from molecule_editor.gui.file_dialogs import get_open_file_names, get_save_file_name
from molecule_editor.gui.view_center_index import build_view_center_key_index
from molecule_editor.gui.main_window_file_tree import MainWindowFileTreeMixin
class MainWindowFileActionsMixin(MainWindowFileTreeMixin):
    # Programmatic file activation still switches to the 3D tab via
    # MainWindowFileTreeMixin._add_file_group_impl: self.tabs.setCurrentIndex(0)
    def new_file(self) -> None:
        mol = Molecule(
            name="無題.xyz",
            path="",
            atoms=[Atom("H", 0.0, 0.0, 0.0)],
            source_format="xyz",
            comment="new molecule",
            modified=True,
        )
        self._add_molecule(mol)
        self.statusBar().showMessage("原点に水素原子を持つ新規構造を作成しました", 5000)

    def open_files(self) -> None:
        # Native file dialog residence time is user wait, not Molevia responsiveness.
        # Close any toolbar/button transaction before the blocking dialog is shown,
        # then start the real file-load transaction only after paths are confirmed.
        self._settle_input_before_native_file_dialog()
        with ux_input_transaction("file_dialog_open", input_name="open_files", excluded_user_wait=True):
            ux_input_accepted(surface="open_action_triggered")
            ux_input_first_feedback(surface="native_file_dialog_about_to_open")
            ux_input_state_commit(surface="native_file_dialog_requested")
            ux_input_settled(surface="native_file_dialog_about_to_open", excluded_user_wait=True)
        controller = getattr(self, "_vtk_prewarm_controller", None)
        if controller is not None:
            controller.schedule_for_file_dialog()
        paths, _ = get_open_file_names(
            self,
            title="ファイルを開く",
            file_filter=SUPPORTED_STRUCTURE_FILTER,
        )
        if paths:
            self.open_paths(paths, source="file_dialog_confirmed")
            return
        with ux_input_transaction("file_dialog_cancel", input_name="open_files", excluded_user_wait=True):
            ux_input_accepted(surface="native_file_dialog_returned")
            ux_input_first_feedback(surface="file_dialog_cancelled")
            ux_input_dropped(reason="file_dialog_cancel", surface="native_file_dialog")
            ux_input_settled(surface="file_dialog_cancelled")

    def _settle_input_before_native_file_dialog(self) -> None:
        """End the current button/toolbar input before entering QFileDialog.

        The native QFileDialog open call is blocking.  If a
        toolbar/button ``MouseButtonRelease`` transaction stays open across the
        call, the time the user spends choosing a file is incorrectly counted as
        Molevia latency.
        """

        context = current_ux_input()
        if context is None:
            return
        ux_input_state_commit(surface="native_file_dialog_about_to_open", excluded_user_wait=True)
        ux_input_settled(surface="native_file_dialog_about_to_open", excluded_user_wait=True)

    def _should_load_paths_async(self, paths: List[str], *, source: str = "user") -> bool:
        if source == "startup":
            return True
        if len(paths) > 1:
            return True
        for path in paths:
            try:
                if Path(path).stat().st_size >= 1_000_000:
                    return True
            except OSError:
                continue
        return False

    def _prewarm_startup_molecule_view(self) -> None:
        controller = getattr(self, "_vtk_prewarm_controller", None)
        if controller is not None:
            with startup_span("file_open.startup_view_prewarm"):
                controller.prewarm_for_startup_file()
            return
        view = getattr(self, "view", None)
        ensure_view = getattr(view, "ensure_view", None) if view is not None else None
        if callable(ensure_view) and not bool(getattr(view, "is_initialized", False)):
            with startup_span("file_open.startup_view_prewarm"):
                ensure_view()
    def cancel_file_loading(self) -> None:
        mark_file_loading_cancel_requested(self)
        try:
            self._file_loader.cancel()
        except Exception:
            pass
        self.statusBar().showMessage("ファイル読み込みの中断を要求しました。読み込めた構造まで表示します。", 5000)

    def open_paths(self, paths: List[str], *, asynchronous: bool = True, source: str = "user") -> None:
        path_count = len(paths or [])
        force_file_load_transaction = source == "file_dialog_confirmed"
        should_trace_file_load = source != "startup" and (force_file_load_transaction or current_ux_input() is None)
        if should_trace_file_load:
            with ux_input_transaction(
                "file_open_load",
                input_name=str(source or "user"),
                path_count=path_count,
                asynchronous=bool(asynchronous),
                source=source,
                legacy_input_type="file_open_paths",
            ):
                ux_input_accepted(surface="file_paths_confirmed")
                with perf_span("gui.file_actions.open_paths", path_count=path_count, asynchronous=asynchronous, source=source):
                    result = self._open_paths_impl(paths, asynchronous=asynchronous, source=source)
                ux_input_state_commit(surface="file_load_started_or_completed")
                return result
        with perf_span("gui.file_actions.open_paths", path_count=path_count, asynchronous=asynchronous, source=source):
            return self._open_paths_impl(paths, asynchronous=asynchronous, source=source)

    def _open_paths_impl(self, paths: List[str], *, asynchronous: bool = True, source: str = "user") -> None:
        paths = [str(p) for p in paths if p]
        if not paths:
            ux_input_dropped(reason="no_file_paths", surface="file_open_load")
            return
        if any(Path(path).suffix.lower() == CRYSTAL_COMPARISON_SUFFIX for path in paths) and not (paths := self._open_crystal_comparison_paths(paths)):
            return
        if asynchronous and self._should_load_paths_async(paths, source=source):
            if self._file_loader.is_running():
                self.statusBar().showMessage("現在のファイル読み込みが完了してから再度実行してください。", 5000)
                ux_input_first_feedback(surface="file_loader_busy_message", path_count=len(paths))
                ux_input_dropped(reason="file_loader_busy", surface="file_open_load")
                QtWidgets.QMessageBox.information(self, "読み込み中", "現在のファイル読み込みが完了してから再度実行してください。")
                return
            self._show_file_open_loading_feedback(paths, asynchronous=True, source=source)
            ux_input_state_commit(surface="background_loader_start_requested", path_count=len(paths))
            with startup_span("file_open.async_loader_start", path_count=len(paths), source=source):
                loader_started = self._file_loader.start(paths)
            if loader_started:
                if source == "startup":
                    # Build QVTK while the parser worker is already running.
                    self._prewarm_startup_molecule_view()
                return
            ux_input_dropped(reason="background_loader_start_failed", surface="file_open_load")

        loaded_any = False
        self._show_file_open_loading_feedback(paths, asynchronous=False, source=source)
        try:
            for index, path in enumerate(paths, start=1):
                if getattr(self, "_file_loading_cancel_requested", False):
                    break
                QtWidgets.QApplication.processEvents()
                if getattr(self, "_file_loading_cancel_requested", False):
                    break
                try:
                    with startup_span("file_open.sync_read", path=path):
                        with perf_span("gui.file_actions.read_structure_documents.sync", path=path):
                            documents = read_structure_documents(
                                path,
                                document_load_options_from_preferences(
                                    getattr(getattr(self, "preferences", None), "file_loading", FileLoadingPreferences()),
                                    crystal_display_preferences=getattr(getattr(self, "preferences", None), "crystal_display", None),
                                    auto_bond_order_inference=self.preferences.visual.auto_bond_order_inference,
                                ),
                            )
                except Exception as exc:
                    QtWidgets.QMessageBox.critical(self, "読み込みエラー", f"{path}\n\n{exc}")
                    self._on_file_loading_progress(index, len(paths), path)
                    continue
                with perf_span("gui.file_actions.documents_to_molecules.sync", path=path, document_count=len(documents)):
                    mols = documents_to_molecules(documents)
                if mols:
                    self._add_file_group(path, mols, activate=True)
                    loaded_any = True
                self._on_file_loading_progress(index, len(paths), path)
                QtWidgets.QApplication.processEvents()
        finally:
            self._file_loader_loaded_any = loaded_any
            self._on_file_loading_finished()
    def _show_file_open_loading_feedback(self, paths: List[str], *, asynchronous: bool, source: str = "user") -> None:
        show_file_open_loading_feedback(self, paths, asynchronous=asynchronous, source=source)

    def _on_file_loading_started(self, total: int = 0) -> None:
        self._file_loading_active = True
        self._file_loading_cancel_requested = False
        self._file_loader_loaded_any = False
        self._file_loading_total = max(0, int(total or 0))
        self._file_loading_completed = 0
        open_action = getattr(self, "open_action", None)
        if open_action is not None:
            open_action.setEnabled(False)
        clear_action = getattr(self, "clear_open_files_action", None)
        if clear_action is not None:
            clear_action.setEnabled(False)
        if isinstance(self, QtWidgets.QWidget):
            begin_file_loading_progress(self, self._file_loading_total)
            ensure_file_loading_cancel_button(self, self.cancel_file_loading)

    def _on_file_loading_progress(self, completed: int, total: int, path: str = "") -> None:
        completed = max(0, int(completed or 0))
        total = max(0, int(total or 0))
        self._file_loading_completed = completed
        if total:
            self._file_loading_total = total
        update_file_loading_progress(self, completed, self._file_loading_total, path)

    def _on_file_loading_parser_progress(self, current: int, total: int, path: str = "", phase: str = "") -> None:
        if isinstance(self, QtWidgets.QWidget):
            update_file_loading_phase(self, int(current or 0), int(total or 0), str(path or ""), str(phase or ""))

    def _on_file_loaded_async(self, result: object) -> None:
        path = str(getattr(result, "path", "") or "")
        with ux_input_transaction("file_open_async_result", input_name=Path(path).name or "async_result", path=path):
            ux_input_accepted(surface="loader_result_ready")
            ux_input_first_feedback(surface="file_parse_complete", path=path)
            with startup_span("file_open.async_result", path=path):
                with perf_span("gui.file_actions.on_file_loaded_async", path=path):
                    result_value = self._on_file_loaded_async_impl(result, path)
            ux_input_state_commit(surface="file_tree_updated", path=path)
            return result_value

    def _on_file_loaded_async_impl(self, result: object, path: str) -> None:
        if bool(getattr(result, "cancelled", False)):
            return
        error = str(getattr(result, "error", "") or "")
        if error:
            QtWidgets.QMessageBox.critical(self, "読み込みエラー", f"{path}\n\n{error}")
            return
        documents = getattr(result, "documents", ()) or ()
        with startup_span("file_open.documents_to_molecules", path=path, document_count=len(documents)):
            with perf_span("gui.file_actions.documents_to_molecules.async", path=path, document_count=len(documents)):
                mols = documents_to_molecules(documents)
        if mols:
            with startup_span("file_open.add_file_group", path=path, molecule_count=len(mols)):
                self._add_file_group(path, mols, activate=True)
            self._file_loader_loaded_any = True

    def _on_file_loading_finished(self) -> None:
        with perf_span("gui.file_actions.on_file_loading_finished"):
            return self._on_file_loading_finished_impl()

    def _on_file_loading_finished_impl(self) -> None:
        loaded_any = bool(self._file_loader_loaded_any)
        was_cancelled = bool(getattr(self, "_file_loading_cancel_requested", False))
        self._file_loading_active = False
        self._file_loader_loaded_any = False
        self._file_loading_total = 0
        self._file_loading_completed = 0
        if isinstance(self, QtWidgets.QWidget):
            hide_file_loading_progress(self)
            hide_file_loading_cancel_button(self)
        if loaded_any:
            self._refresh_side_texts()
            if was_cancelled:
                self.statusBar().showMessage("ファイル読み込みを中断しました。読み込めた構造まで表示しています", 5000)
            else:
                self.statusBar().showMessage("ファイル読み込みが完了しました", 4000)
        else:
            self.statusBar().showMessage("ファイル読み込みを中断しました" if was_cancelled else "ファイル読み込みを終了しました", 3000)
        self._file_loading_cancel_requested = False
        self._update_actions_enabled()
        paths = perf_trace_paths()
        if paths:
            flush_perf_summary()
            self.statusBar().showMessage(f"性能計測ログ: {paths.get('root', '')}", 8000)

    def clear_open_files(self) -> None:
        self.molecules.clear()
        self._undo.clear()
        self._redo.clear()
        self.tree.clear()
        self._mol_tree_items.clear()
        self._file_tree_items.clear()
        if hasattr(self, "_structure_sets"):
            self._structure_sets.clear()
        self.view.set_molecule(None, reset_camera=False)
        self._current_view_center_key = None
        self._shared_view_camera_state = None
        self._file_group_counter = 0
        self._view_center_key_index = {}
        self._view_center_key_index_dirty = False
        self._mark_side_texts_dirty(coordinate=True, summary=True, calculation=True)
        self._refresh_side_texts(update_coordinate=True)
        self._stop_gaussian_animation()
        self._stop_frequency_animation(restore=False)
        (getattr(self, "_request_tool_area_update", self._update_tool_area))(None)
        self._update_actions_enabled()
        self.statusBar().showMessage("読み込み済み分子をクリアしました", 3000)

    def _molecule_tree_title(self, mol: Molecule, fallback: str) -> str:
        title = (mol.comment or "").strip()
        if not title:
            title = fallback
        return title.replace("\n", " ").strip() or fallback

    def _default_camera_projection_for_molecule(self, mol: Optional[Molecule]) -> str:
        if mol is not None:
            try:
                if is_crystal_document(mol):
                    return DEFAULT_CRYSTAL_CAMERA_PROJECTION
            except Exception:
                if mol.metadata.get("crystal_view") or str(mol.source_format or "").lower() == "cif":
                    return DEFAULT_CRYSTAL_CAMERA_PROJECTION
        return DEFAULT_MOLECULE_CAMERA_PROJECTION

    def _camera_projection_for_molecule(self, mol: Optional[Molecule]) -> str:
        if mol is None:
            return DEFAULT_MOLECULE_CAMERA_PROJECTION
        mode = str(mol.metadata.get("camera_projection_mode") or "")
        if mode in CAMERA_PROJECTION_MODES:
            return mode
        mode = self._default_camera_projection_for_molecule(mol)
        mol.metadata.setdefault("camera_projection_mode", mode)
        return mode

    def _store_camera_projection_for_molecule(self, mol: Optional[Molecule], mode: Optional[str] = None) -> None:
        if mol is None:
            return
        selected = str(mode or self.view.camera_projection_mode or "")
        if selected in CAMERA_PROJECTION_MODES:
            mol.metadata["camera_projection_mode"] = selected

    def _tree_item_base_title(self, item: QtWidgets.QTreeWidgetItem, mol: Optional[Molecule] = None) -> str:
        title = str(item.data(0, TREE_TITLE_ROLE) or "").strip()
        if title:
            return title
        if mol is not None:
            title = str(mol.metadata.get("tree_title_base") or "").strip()
            if title:
                return title
            return self._molecule_tree_title(mol, mol.name)
        return item.text(0).rstrip("*")

    def _set_tree_item_base_title(self, item: QtWidgets.QTreeWidgetItem, title: str, mol: Optional[Molecule] = None) -> None:
        title = str(title or "").replace("\n", " ").strip()
        if not title:
            title = self._molecule_tree_title(mol, mol.name) if mol is not None else "Untitled"
        item.setData(0, TREE_TITLE_ROLE, title)
        if mol is not None:
            mol.metadata["tree_title_base"] = title
        item.setText(0, f"{title}{'*' if bool(getattr(mol, 'modified', False)) else ''}")

    def _compute_common_view_center(self, mols: List[Molecule]) -> Optional[Tuple[float, float, float]]:
        total_x = total_y = total_z = 0.0
        count = 0
        for mol in mols:
            for x, y, z in iter_molecule_positions(mol):
                total_x += x
                total_y += y
                total_z += z
                count += 1
        if count <= 0:
            return None
        return (total_x / count, total_y / count, total_z / count)

    def _assign_file_view_center(self, file_path: str, mols: List[Molecule]) -> None:
        center = self._compute_common_view_center(mols)
        self._file_group_counter += 1
        key = f"file:{file_path}#{self._file_group_counter}"
        for mol in mols:
            mol.metadata["view_center_key"] = key
            if center is not None:
                mol.metadata["view_center_xyz"] = center
        self._mark_view_center_key_index_dirty()

    def _mark_view_center_key_index_dirty(self) -> None:
        self._view_center_key_index_dirty = True

    def _rebuild_view_center_key_index(self) -> None:
        self._view_center_key_index = build_view_center_key_index(self.molecules, self._view_center_key_for_molecule)
        self._view_center_key_index_dirty = False

    def _molecules_for_view_center_key(self, key: str) -> List[Molecule]:
        if not hasattr(self, "_view_center_key_index") or getattr(self, "_view_center_key_index_dirty", True):
            self._rebuild_view_center_key_index()
        return list(self._view_center_key_index.get(str(key), []))

    def _view_center_key_for_molecule(self, mol: Molecule) -> str:
        key = mol.metadata.get("view_center_key")
        if key:
            return str(key)
        file_path = str(mol.metadata.get("file_path") or mol.path or "")
        if file_path:
            return f"file:{file_path}"
        return f"molecule:{id(mol)}"

    def _view_center_for_molecule(self, mol: Molecule) -> Optional[Tuple[float, float, float]]:
        value = mol.metadata.get("view_center_xyz")
        if isinstance(value, (list, tuple)) and len(value) >= 3:
            try:
                return (float(value[0]), float(value[1]), float(value[2]))
            except Exception:
                pass
        return self._compute_common_view_center([mol])

    def _store_view_center_for_key(self, key: str, center: Tuple[float, float, float]) -> None:
        with perf_span("gui.file_actions.store_view_center_for_key", molecule_count=len(getattr(self, "molecules", []))):
            return self._store_view_center_for_key_impl(key, center)

    def _store_view_center_for_key_impl(self, key: str, center: Tuple[float, float, float]) -> None:
        if not key:
            return
        stored = (float(center[0]), float(center[1]), float(center[2]))
        targets = self._molecules_for_view_center_key(key)
        if not targets:
            # Preserve the old full-scan fallback for externally mutated keys.
            self._mark_view_center_key_index_dirty()
            targets = self._molecules_for_view_center_key(key)
        perf_event("gui.file_actions.view_center_key_index_lookup", key=str(key), target_count=len(targets))
        for mol in targets:
            mol.metadata["view_center_xyz"] = stored

    def _on_view_center_changed(self, center_obj: object) -> None:
        with perf_span("gui.file_actions.on_view_center_changed"):
            return self._on_view_center_changed_impl(center_obj)

    def _on_view_center_changed_impl(self, center_obj: object) -> None:
        mol = self.view.molecule
        if mol is None:
            return
        try:
            center = tuple(float(v) for v in center_obj)  # type: ignore[arg-type]
        except Exception:
            return
        if len(center) < 3:
            return
        key = self._view_center_key_for_molecule(mol)
        self._store_view_center_for_key(key, (center[0], center[1], center[2]))

    def _display_molecule_from_tree(self, mol: Molecule, *, reset_camera: bool = False) -> None:
        with startup_span("file_open.display_molecule", atom_count=molecule_atom_count(mol), bond_count=molecule_bond_count(mol), reset_camera=reset_camera):
            with perf_span("gui.file_actions.display_molecule_from_tree", atom_count=molecule_atom_count(mol), bond_count=molecule_bond_count(mol), reset_camera=reset_camera):
                return self._display_molecule_from_tree_impl(mol, reset_camera=reset_camera)

    def _display_molecule_from_tree_impl(self, mol: Molecule, *, reset_camera: bool = False) -> None:
        if handle_lazy_cif_block_before_tree_display(self, mol):
            return
        with perf_span("gui.file_actions.display.document_capabilities", atom_count=molecule_atom_count(mol)):
            capabilities = self._document_capabilities(mol)
        if not capabilities.geometry_editable:
            with perf_span("gui.file_actions.display.close_edit_or_builder_modes"):
                if self._edit_mode_enabled:
                    self._edit_mode_enabled = False
                    blocker = QtCore.QSignalBlocker(self.edit_mode_action)
                    try:
                        self.edit_mode_action.setChecked(False)
                    finally:
                        del blocker
                if self._build_mode_enabled:
                    self._build_mode_enabled = False
                    blocker = QtCore.QSignalBlocker(self.build_mode_action)
                    try:
                        self.build_mode_action.setChecked(False)
                    finally:
                        del blocker
                    self._close_structure_builder_dialog(sync_modes_on_close=False)
        current_mol = getattr(self.view, "molecule", None)
        with perf_span("gui.file_actions.display.store_previous_camera", had_previous=current_mol is not None, molecule_changed=current_mol is not mol):
            if current_mol is not None and current_mol is not mol:
                self._store_camera_projection_for_molecule(current_mol)
                self._store_view_camera_state_for_current_molecule()
        restore_scene, scene_view, scene_camera = self._crystal_scene_state_for_switch(current_mol, mol)
        with perf_span("gui.file_actions.display.build_preliminary_camera_plan", reset_camera=reset_camera):
            key = self._view_center_key_for_molecule(mol)
            center_changed = key != self._current_view_center_key
            policy = self._view_camera_policy()
            saved_camera_state = self._camera_state_for_key(self._view_camera_key_for_molecule(mol)) if policy == "per_file" else None
            preliminary_plan = build_camera_transition_plan(
                policy=policy,
                reset_requested=reset_camera,
                saved_camera_state=saved_camera_state,
                shared_camera_state=getattr(self, "_shared_view_camera_state", None),
                center_changed=False,
                center=None,
            )
        if (not mol.metadata.get("crystal_scene_path") and mol.metadata.get("crystal_display_mode") != "packing_fractional"
                and hasattr(self, "_apply_crystal_settings_for_molecule") and self._is_crystal_molecule(mol)):
            with perf_span("gui.file_actions.display.apply_crystal_settings_for_molecule"):
                self._apply_crystal_settings_for_molecule(mol, reset_camera=preliminary_plan.reset_camera, refresh_view=False)
        with perf_span("gui.file_actions.display.resolve_view_center", center_changed=center_changed):
            center = self._view_center_for_molecule(mol)
        with perf_span("gui.file_actions.display.build_camera_plan", policy=policy, center_changed=center_changed, reset_camera=reset_camera):
            camera_plan = build_camera_transition_plan(
                policy=policy,
                reset_requested=reset_camera,
                saved_camera_state=saved_camera_state,
                shared_camera_state=getattr(self, "_shared_view_camera_state", None),
                center_changed=center_changed,
                center=center,
            )
        with perf_span("gui.file_actions.display.camera_projection_for_molecule"):
            self._camera_projection_for_molecule(mol)
        if not (restore_scene and current_mol is mol) and hasattr(self, "_apply_visual_settings_for_molecule"):
            with perf_span("gui.file_actions.display.apply_visual_settings_for_molecule"):
                self._apply_visual_settings_for_molecule(mol)
        if isinstance(scene_view, dict):
            self._apply_captured_crystal_scene_view(scene_view)
        if isinstance(scene_camera, dict):
            camera_plan = CameraTransitionPlan(camera_state=scene_camera)
        with perf_span("gui.file_actions.display.view_set_molecule_call", reset_camera=camera_plan.reset_camera):
            self.view.set_molecule(
                mol,
                reset_camera=camera_plan.reset_camera,
                camera_state=camera_plan.camera_state,
                view_center=camera_plan.view_center,
            )
        if hasattr(self, "_sync_camera_projection_controls"):
            with perf_span("gui.file_actions.display.sync_camera_projection_controls"):
                self._sync_camera_projection_controls()
        if center_changed and center is not None:
            with perf_span("gui.file_actions.display.store_new_view_center"):
                self._store_view_center_for_key(key, center)
        self._current_view_center_key = key
        with perf_span("gui.file_actions.display.sync_overlay_actions"):
            self._sync_overlay_actions(mol)
        with perf_span("gui.file_actions.display.sync_crystal_actions"):
            self._sync_crystal_actions(mol)
        with perf_span("gui.file_actions.display.apply_workspace"):
            self._apply_workspace_for_current_molecule()
        if hasattr(self, "_sync_workflow_state_for_molecule"):
            with perf_span("gui.file_actions.display.sync_workflow_state"):
                self._sync_workflow_state_for_molecule(mol)
        if restore_scene and current_mol is not mol:
            self._show_crystal_scene_issues(mol)
        from molecule_editor.gui.bond_order_enrichment import schedule_pending_bond_order_enrichment; schedule_pending_bond_order_enrichment(self, mol)
    def _register_molecule(self, mol: Molecule) -> int:
        return self._register_molecules_batch([mol])[0]

    def _register_molecules_batch(self, mols: List[Molecule]) -> List[int]:
        """Register molecules while invalidating shared indexes only once."""

        indices: List[int] = []
        if not mols:
            return indices
        with startup_span("file_tree.batch_register_documents", molecule_count=len(mols)):
            for mol in mols:
                annotate_document_kind(mol)
                mol.metadata.setdefault("camera_projection_mode", self._default_camera_projection_for_molecule(mol))
                self.molecules.append(mol)
                idx = len(self.molecules) - 1
                self._undo[id(mol)] = []
                self._redo[id(mol)] = []
                indices.append(idx)
            self._mark_view_center_key_index_dirty()
        return indices

    def _add_molecule(self, mol: Molecule, activate: bool = True) -> None:
        with perf_span("gui.file_actions.add_molecule", atom_count=molecule_atom_count(mol), activate=activate):
            return self._add_molecule_impl(mol, activate=activate)

    def _add_molecule_impl(self, mol: Molecule, activate: bool = True) -> None:
        # Used for new unsaved structures.  File-loaded structures go through
        # _add_file_group so the top level is always grouped by file.
        idx = self._register_molecule(mol)
        title = self._molecule_tree_title(mol, mol.name)
        item = QtWidgets.QTreeWidgetItem([title])
        item.setData(0, QtCore.Qt.UserRole, idx)
        self._set_tree_item_base_title(item, title, mol)
        self._set_tree_item_lazy_molecule_summary(item, mol, str(mol.source_format or ""))
        self.tree.addTopLevelItem(item)
        self._mol_tree_items[id(mol)] = item
        mol.metadata.setdefault("view_center_key", f"molecule:{id(mol)}")
        self._mark_view_center_key_index_dirty()
        center = self._compute_common_view_center([mol])
        if center is not None:
            mol.metadata.setdefault("view_center_xyz", center)
        if activate:
            self.tree.setCurrentItem(item)
            self._display_molecule_from_tree(mol, reset_camera=True)
            # 1.1.160: keep the public _add_molecule() helper synchronous.
            # The tree selection path now queues tool-view updates so real UI
            # bursts can be coalesced, but long-standing tests and extension
            # callers expect tool controls to exist immediately after
            # _add_molecule(..., activate=True) returns.  Flush only this
            # explicit activation path; file-open/tree burst paths continue to
            # use the coalesced request API.
            flush_tool_area = getattr(self, "_flush_requested_tool_area_update", None)
            if callable(flush_tool_area):
                flush_tool_area()

    def save_current(self) -> None:
        mol = self.view.molecule
        if mol is None or self._save_current_crystal_scene(mol):
            return
        if not mol.path or mol.source_format == "gaussian_log":
            self.save_current_as()
            return
        try:
            save_structure_file(mol, mol.path)
            self._warn_metadata_loss_for_save(mol, mol.path)
            mol.modified = False
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "保存エラー", str(exc))
            return
        self.statusBar().showMessage(f"保存しました: {mol.path}", 5000)
        self._update_actions_enabled()
        self._update_tree_for_molecule(mol)

    def save_current_as(self) -> None:
        mol = self.view.molecule
        if mol is None:
            return
        default_name = mol.name if Path(mol.name).suffix else f"{mol.name}.xyz"
        path, _ = get_save_file_name(
            self,
            title="名前を付けて保存",
            suggested_name=default_name,
            file_filter=SAVE_STRUCTURE_FILTER,
        )
        if not path:
            return
        if not Path(path).suffix:
            path += ".xyz"
        try:
            save_structure_file(mol, path)
            self._warn_metadata_loss_for_save(mol, path)
            mol.path = path
            mol.name = Path(path).name
            mol.metadata.pop("crystal_scene_path", None)
            mol.source_format = Path(path).suffix.lower().lstrip(".") or "xyz"
            mol.read_only = False
            # Save As changes the file path only.  Calculation logs and CIF
            # documents remain locked; users create an editable copy explicitly
            # from the tree context menu when they want to modify coordinates.
            annotate_document_kind(mol)
            mol.modified = False
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "保存エラー", str(exc))
            return
        self.statusBar().showMessage(f"保存しました: {path}", 5000)
        self._update_tree_for_molecule(mol)
        self._refresh_side_texts()
