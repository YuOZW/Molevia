from __future__ import annotations

"""Main-window orchestration for molecular-orbital analysis and async drawing."""

from dataclasses import dataclass
import time
from typing import TYPE_CHECKING, Any

from PySide6 import QtCore, QtWidgets

from molecule_editor.config.constants import MO_MODES
from molecule_editor.core.models import CubeData, Molecule
from molecule_editor.core.performance import perf_event, perf_span

if TYPE_CHECKING:
    from molecule_editor.gui.mo_compute_worker import MoComputeController


@dataclass
class _MoDisplayContext:
    molecule: Molecule
    target: dict[str, Any]
    settings: dict[str, Any]
    request_started: float


class MainWindowMoAnalysisMixin:
    """Keep MO-specific async/cache behavior out of the already-large MainWindow."""

    def _ensure_mo_compute_controller(self) -> MoComputeController:
        controller = getattr(self, "_mo_compute_controller", None)
        if controller is not None:
            return controller
        from molecule_editor.gui.mo_compute_worker import MoComputeController

        controller = MoComputeController(self)
        controller.resultReady.connect(self._on_mo_compute_result)
        self._mo_compute_controller = controller
        self._mo_display_contexts: dict[int, _MoDisplayContext] = {}
        try:
            self.destroyed.connect(lambda _obj=None, c=controller: c.shutdown())
        except Exception:
            pass
        return controller


    def _ensure_mo_idle_precompute_scheduler(self):
        scheduler = getattr(self, "_mo_idle_precompute_scheduler", None)
        if scheduler is not None:
            return scheduler
        from molecule_editor.gui.mo_idle_precompute import MoIdlePrecomputeScheduler

        scheduler = MoIdlePrecomputeScheduler(self, self._ensure_mo_compute_controller())
        self._mo_idle_precompute_scheduler = scheduler
        try:
            self.destroyed.connect(lambda _obj=None, item=scheduler: item.shutdown())
        except Exception:
            pass
        return scheduler

    def _invalidate_mo_compute_requests(self) -> None:
        scheduler = getattr(self, "_mo_idle_precompute_scheduler", None)
        if scheduler is not None:
            scheduler.cancel(invalidate_active=True)
        controller = getattr(self, "_mo_compute_controller", None)
        if controller is not None:
            controller.invalidate()
        contexts = getattr(self, "_mo_display_contexts", None)
        if isinstance(contexts, dict):
            contexts.clear()

    def show_mo_analysis_window(self) -> None:
        mol = self.view.molecule
        if mol is None:
            QtWidgets.QMessageBox.information(self, "分子軌道解析", "先に分子を読み込んで選択してください。")
            return

        for dialog in list(self._orbital_analysis_dialogs):
            if not dialog.isVisible():
                self._orbital_analysis_dialogs.remove(dialog)
                continue
            if getattr(dialog, "molecule", None) is mol:
                dialog.raise_()
                dialog.activateWindow()
                return

        from molecule_editor.gui.busy_context import busy_status

        with busy_status(self, "分子軌道解析UIを読み込み中..."):
            from molecule_editor.gui.orbital_analysis_dialog import OrbitalAnalysisDialog

            dialog = OrbitalAnalysisDialog(mol, self)
        volume_defaults = getattr(getattr(self, "preferences", None), "volume_defaults", None)
        if volume_defaults is not None:
            try:
                dialog.grid_spacing_control.setValue(float(volume_defaults.grid_spacing))
                default_iso = float(volume_defaults.isovalue)
                # The generic volume preference remains the MO/cube default.
                # Electron/spin density keep their kind-specific physical defaults.
                dialog._isovalue_by_kind["molecular_orbital"] = default_iso
                if dialog.selected_data_kind() == "molecular_orbital":
                    dialog.iso_control.setValue(default_iso)
            except Exception:
                pass
        dialog.drawRequested.connect(self._draw_fchk_orbital_from_dialog)
        dialog.finished.connect(lambda _result, d=dialog: self._unregister_orbital_analysis_dialog(d))
        self._orbital_analysis_dialogs.append(dialog)
        dialog.show()
        self._update_visualization_tool_restriction()
        dialog.raise_()
        dialog.activateWindow()

    def _unregister_orbital_analysis_dialog(self, dialog: object) -> None:
        if dialog in self._orbital_analysis_dialogs:
            self._orbital_analysis_dialogs.remove(dialog)
        self._invalidate_mo_compute_requests()
        self.view.clear_cube_display()
        self._refresh_side_texts()
        self._update_visualization_tool_restriction()
        QtCore.QTimer.singleShot(0, self._update_visualization_tool_restriction)

    def _draw_fchk_orbital_from_dialog(self, target: dict, settings: dict) -> None:
        mol = self.view.molecule
        if mol is None:
            return
        kind = str(target.get("data_kind") or target.get("kind") or settings.get("data_kind") or "molecular_orbital")
        if kind == "molecular_orbital":
            self._request_molecular_orbital_draw(mol, target, settings)
            return
        if kind in {"electron_density", "spin_density"}:
            self._draw_density_from_dialog(mol, kind, settings)
            return
        QtWidgets.QMessageBox.critical(self, "分子軌道解析", f"未対応の表示データです: {kind}")

    def _request_molecular_orbital_draw(self, mol: Molecule, target: dict, settings: dict) -> None:
        from molecule_editor.core.mo_grid_cache import mo_grid_options_from_draw_settings

        request_started = time.perf_counter()
        perf_event("mo.request", mo_index=target.get("index"), spin=target.get("spin") or target.get("spin_label"))
        if not target.get("is_placeholder_drawable", False):
            QtWidgets.QMessageBox.information(
                self,
                "分子軌道解析",
                "この軌道は軌道係数を持たないため、メインウィンドウには描画できません。",
            )
            return

        scheduler = self._ensure_mo_idle_precompute_scheduler()
        scheduler.note_foreground_request()
        controller = self._ensure_mo_compute_controller()
        grid_options = mo_grid_options_from_draw_settings(settings)
        try:
            submission = controller.request(mol, target, grid_options)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "分子軌道解析", f"プレビューの生成開始に失敗しました。\n\n{exc}")
            return

        if submission.cache_hit and submission.cube is not None:
            perf_event("mo.cache_hit_commit", mo_index=submission.cache_key.orbital_index, spin=submission.cache_key.spin)
            self._commit_mo_cube(mol, target, settings, submission.cube, cached=True)
            perf_event("mo.total", elapsed_ms=(time.perf_counter() - request_started) * 1000.0, cached=True)
            return

        contexts = self._mo_display_contexts
        if submission.replaced_request_id is not None:
            contexts.pop(submission.replaced_request_id, None)
        contexts[submission.request_id] = _MoDisplayContext(molecule=mol, target=dict(target), settings=dict(settings), request_started=request_started)
        if submission.deduplicated:
            self.statusBar().showMessage("同じ分子軌道を計算中です…", 2000)
        elif submission.queued:
            self.statusBar().showMessage("新しい分子軌道要求を待機中です…", 2000)
        else:
            self.statusBar().showMessage("分子軌道グリッドをバックグラウンドで生成中です…")

    @QtCore.Slot(object)
    def _on_mo_compute_result(self, raw_result: object) -> None:
        from molecule_editor.gui.mo_compute_worker import MoComputeResult

        if not isinstance(raw_result, MoComputeResult):
            return
        contexts = getattr(self, "_mo_display_contexts", {})
        context = contexts.pop(raw_result.request_id, None)
        if raw_result.stale or context is None:
            perf_event("mo.stale_result_discard", request_id=raw_result.request_id)
            return
        if self.view.molecule is not context.molecule or id(context.molecule) != raw_result.molecule_id:
            perf_event("mo.stale_result_discard", request_id=raw_result.request_id, reason="document_changed")
            return
        if raw_result.error or raw_result.cube is None:
            message = raw_result.error or "MO grid worker returned no volume data"
            QtWidgets.QMessageBox.critical(self, "分子軌道解析", f"プレビューの生成に失敗しました。\n\n{message}")
            self.statusBar().showMessage("分子軌道プレビューの生成に失敗しました", 5000)
            return
        self._commit_mo_cube(context.molecule, context.target, context.settings, raw_result.cube, cached=False)
        perf_event(
            "mo.total",
            elapsed_ms=(time.perf_counter() - context.request_started) * 1000.0,
            cached=False,
            worker_elapsed_ms=raw_result.elapsed_seconds * 1000.0,
        )

    def _draw_density_from_dialog(self, mol: Molecule, kind: str, settings: dict) -> None:
        try:
            from molecule_editor.core.fchk import make_molecule_density_preview_cube

            cube = make_molecule_density_preview_cube(
                mol,
                kind,
                grid_spacing=float(settings.get("grid_spacing", 0.35)),
                padding=float(settings.get("padding", 3.0)),
                max_axis_points=int(settings.get("max_axis_points", 72)),
            )
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "分子軌道解析", f"プレビューの生成に失敗しました。\n\n{exc}")
            return
        label = "電子密度プレビューを表示しました" if kind == "electron_density" else "スピン密度プレビューを表示しました"
        self._commit_volume_cube(settings, cube, label)

    def _commit_mo_cube(self, mol: Molecule, target: dict, settings: dict, cube: CubeData, *, cached: bool) -> None:
        if self.view.molecule is not mol:
            return
        rank = target.get("rank", "MO")
        spin = target.get("spin_label", target.get("spin", ""))
        label = f"軌道プレビューを表示しました: {rank} ({spin})"
        if cached:
            label += " [cache]"
        self._commit_volume_cube(settings, cube, label)
        orbitals = self._orbitals_for_idle_precompute(mol)
        if orbitals:
            from molecule_editor.core.mo_grid_cache import mo_grid_options_from_draw_settings

            self._ensure_mo_idle_precompute_scheduler().arm(
                mol,
                target,
                orbitals,
                mo_grid_options_from_draw_settings(settings),
            )

    @staticmethod
    def _orbitals_for_idle_precompute(mol: Molecule) -> list[dict[str, Any]]:
        metadata = getattr(mol, "metadata", {}) or {}
        for container_name in ("orbital_analysis", "fchk"):
            container = metadata.get(container_name)
            if not isinstance(container, dict):
                continue
            orbitals = container.get("orbitals")
            if isinstance(orbitals, (list, tuple)) and orbitals:
                return [dict(item) for item in orbitals if isinstance(item, dict)]
        return []

    def _commit_volume_cube(self, settings: dict, cube: CubeData, label: str) -> None:
        mode = settings.get("mode")
        if mode in MO_MODES:
            self.view.mo_mode = mode
        self.view.mo_opacity = max(0.0, min(1.0, float(settings.get("opacity", self.view.mo_opacity))))
        for legacy_key in ("mesh_smoothing", "smoothing_iterations", "smoothing_pass_band"):
            cube.render_options.pop(legacy_key, None)
        if cube.kind == "molecular_orbital":
            perf_event("mo.surface_policy", pipeline="direct")
        with perf_span("mo.actor_commit"):
            iso = float(settings.get("isovalue", 0.0))
            self.view.attach_cube(cube, isovalue=iso if iso > 0.0 else None)
            self._register_current_cube_in_volume_manager(note="generated from molecular-orbital analysis")
        perf_event("mo.first_render", kind=cube.kind, isovalue=iso if iso > 0.0 else self.view.mo_isovalue)
        self.tabs.setCurrentIndex(0)
        self.statusBar().showMessage(label, 5000)
        self._refresh_side_texts()
