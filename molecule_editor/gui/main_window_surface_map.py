from __future__ import annotations

"""MainWindow controller for Cube/ESP/surface-map analysis."""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets

if TYPE_CHECKING:
    from molecule_editor.core.surface_manager import SurfaceManager
    from molecule_editor.core.surface_map_workflow import EspGenerationRequest, MappedSurfaceDisplayRequest, SurfaceDisplayRequest
    from molecule_editor.core.volume_cache import VolumeCacheEntry


class MainWindowSurfaceMapMixin:
    def _surface_request_matches_current_document(self, entry: VolumeCacheEntry) -> bool:
        from molecule_editor.core.volume_cache import molecule_volume_source_id

        mol = self.view.molecule
        if mol is None or str(entry.key.source_id) != molecule_volume_source_id(mol):
            self.statusBar().showMessage(
                "表面解析の対象文書が切り替わっています。対象文書を表示してから再適用してください。",
                6000,
            )
            return False
        return True

    def _get_surface_map_manager(self) -> SurfaceManager:
        from molecule_editor.core.surface_manager import SurfaceManager

        manager = getattr(self, "_surface_map_manager", None)
        cache = self._get_volume_manager_model().cache
        if manager is None or manager.cache is not cache:
            manager = SurfaceManager(cache=cache)
            self._surface_map_manager = manager
        return manager

    def show_surface_map_window(self) -> None:
        mol = self.view.molecule
        if mol is None:
            QtWidgets.QMessageBox.information(self, "Cube/ESP/表面解析", "先に分子を読み込んで選択してください。")
            return
        from molecule_editor.gui.busy_context import busy_status

        with busy_status(self, "Cube/ESP/表面解析UIを読み込み中..."):
            from molecule_editor.gui.surface_map_dialog import SurfaceMapDialog

        if mol.cube is not None:
            self._register_current_cube_in_volume_manager(note="current display cube")
        dialog = getattr(self, "_surface_map_dialog", None)
        if dialog is not None and dialog.isVisible() and getattr(dialog, "molecule", None) is mol:
            dialog.refresh_entries()
            dialog.raise_()
            dialog.activateWindow()
            return
        dialog = SurfaceMapDialog(mol, self, cache=self._get_volume_manager_model().cache)
        dialog.surfaceDisplayRequested.connect(self._display_surface_map_surface)
        dialog.mappedSurfaceDisplayRequested.connect(self._display_surface_map_mapped)
        dialog.espAddRequested.connect(self._generate_surface_map_esp)
        self._surface_map_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _display_surface_map_surface(self, request: SurfaceDisplayRequest) -> None:
        if not self._surface_request_matches_current_document(request.entry):
            return
        from molecule_editor.core.surface_manager import SurfaceDisplaySettings
        from molecule_editor.gui.surface_map_view import display_surface_request

        display_surface_request(self.view.ensure_view(), request)
        if request.commit:
            settings = SurfaceDisplaySettings(
                isovalue=request.isovalue,
                opacity=request.opacity,
                visible=True,
                show_positive_lobe=request.show_positive,
                show_negative_lobe=request.show_negative,
                color_map="solid",
            )
            self._get_surface_map_manager().register_cube_surface(
                request.cube,
                source_id=request.entry.key.source_id,
                label=request.entry.key.label,
                settings=settings,
                note="Cube/ESP/表面解析から適用",
            )
        self.statusBar().showMessage(f"表面を表示しました: {request.entry.key.label}", 5000)

    def _display_surface_map_mapped(self, request: MappedSurfaceDisplayRequest) -> None:
        if not self._surface_request_matches_current_document(request.surface_entry):
            return
        from molecule_editor.core.surface_manager import SurfaceDisplaySettings
        from molecule_editor.gui.surface_map_view import display_mapped_surface_request

        display_mapped_surface_request(self.view.ensure_view(), request)
        if request.commit:
            manager = self._get_surface_map_manager()
            surface = manager.register_cube_surface(
                request.surface_entry.cube,
                source_id=request.surface_entry.key.source_id,
                label=request.surface_entry.key.label,
                settings=SurfaceDisplaySettings(
                    isovalue=request.isovalue,
                    opacity=request.opacity,
                    visible=True,
                    show_positive_lobe=request.show_positive,
                    show_negative_lobe=request.show_negative,
                    color_map="esp",
                ),
                note="表面カラーマップ適用",
            )
            color = manager.register_esp_surface(
                request.color_entry.cube,
                source_id=request.color_entry.key.source_id,
                label=request.color_entry.key.label,
            )
            manager.set_color_map(surface.surface_id, color_map="esp", mapped_color_surface_id=color.surface_id)
        suffix = "（色グリッド再サンプリング）" if request.resampled else ""
        self.statusBar().showMessage(
            f"表面を色付けしました: {request.surface_entry.key.label} ← {request.color_entry.key.label}{suffix}",
            6000,
        )

    def _generate_surface_map_esp(self, request: EspGenerationRequest) -> None:
        mol = self.view.molecule
        if mol is None:
            return
        from molecule_editor.gui.busy_context import busy_status

        try:
            with busy_status(self, "ESPグリッドを生成中..."):
                from molecule_editor.core.surface_map_workflow import SurfaceMapWorkflow

                workflow = SurfaceMapWorkflow(self._get_volume_manager_model().cache)
                prepared = workflow.prepare_esp_volume(mol, quality=request.quality, charge_source=request.charge_source)
                entry = workflow.register_esp_volume(prepared)
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "Cube/ESP/表面解析", f"ESPグリッドを生成できませんでした。\n{exc}")
            return
        manager_dialog = getattr(self, "_volume_manager_dialog", None)
        if manager_dialog is not None:
            try:
                manager_dialog.refresh()
            except Exception:
                pass
        dialog = getattr(self, "_surface_map_dialog", None)
        if dialog is not None:
            try:
                dialog.refresh_entries()
            except Exception:
                pass
        self.statusBar().showMessage(f"ESPをボリューム／グリッド管理へ追加しました: {entry.key.label}", 6000)
