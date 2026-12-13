from __future__ import annotations

"""MainWindow controller for Cube arithmetic result lifecycle."""

import re
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6 import QtWidgets

from molecule_editor.gui.file_dialogs import get_save_file_name

if TYPE_CHECKING:
    from molecule_editor.core.cube_math_workflow import PreparedCubeMathResult


class MainWindowCubeMathMixin:
    def show_cube_math_window(self) -> None:
        from molecule_editor.gui.busy_context import busy_status

        with busy_status(self, "Cube演算UIを読み込み中..."):
            from molecule_editor.gui.cube_math_dialog import CubeMathDialog, CubeMathDialogModel

        model = self._get_volume_manager_model()
        dialog = CubeMathDialog(CubeMathDialogModel(model.cache.entries()), self)
        dialog.resultAddRequested.connect(self._add_cube_math_result_to_volume_manager)
        dialog.resultDisplayRequested.connect(self._display_cube_math_result)
        dialog.resultSaveRequested.connect(self._save_cube_math_result)
        dialog.exec()

    def _add_cube_math_result_to_volume_manager(self, prepared: PreparedCubeMathResult) -> None:
        from molecule_editor.core.cube_math_workflow import register_cube_math_result

        model = self._get_volume_manager_model()
        entry = register_cube_math_result(model.cache, prepared)
        manager_dialog = getattr(self, "_volume_manager_dialog", None)
        if manager_dialog is not None:
            try:
                manager_dialog.refresh()
            except Exception:
                pass
        self.statusBar().showMessage(f"Volume Managerへ追加しました: {entry.key.label}", 5000)

    def _display_cube_math_result(self, prepared: PreparedCubeMathResult) -> None:
        mol = self.view.molecule
        if mol is None:
            QtWidgets.QMessageBox.information(self, "Cube演算", "先に分子を読み込んで選択してください。")
            return
        self.view.attach_cube(prepared.cube)
        try:
            self.tabs.setCurrentIndex(0)
        except Exception:
            pass
        self.statusBar().showMessage(f"Cube演算結果を表示しました: {prepared.cube.label}", 5000)
        refresh = getattr(self, "_refresh_side_texts", None)
        if callable(refresh):
            refresh()

    def _save_cube_math_result(self, prepared: PreparedCubeMathResult) -> None:
        mol = self.view.molecule
        if mol is None:
            QtWidgets.QMessageBox.information(self, "Cube演算", "Cube保存には対応する分子構造が必要です。")
            return

        safe_name = self._cube_math_safe_filename(prepared.cube.label or "cube_math_result")
        initial_dir = ""
        if getattr(mol, "path", ""):
            try:
                initial_dir = str(Path(str(mol.path)).resolve().parent / f"{safe_name}.cube")
            except Exception:
                initial_dir = f"{safe_name}.cube"
        else:
            initial_dir = f"{safe_name}.cube"

        path, _selected_filter = get_save_file_name(
            self,
            title="Cube演算結果を保存",
            suggested_name=f"{safe_name}.cube",
            file_filter="Gaussian Cube (*.cube *.cub);;すべてのファイル (*)",
            preferred_path=initial_dir,
        )
        if not path:
            return
        if not str(path).lower().endswith((".cube", ".cub")):
            path = str(path) + ".cube"

        try:
            from molecule_editor.core.molecule_io import write_cube

            write_cube(
                str(path),
                mol,
                prepared.cube,
                title=prepared.cube.label or "Molevia Cube math result",
                comment="Molevia Cube math; " + prepared.provenance.note(),
            )
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "Cube演算", f"Cubeファイルを保存できませんでした。\n{exc}")
            return
        self.statusBar().showMessage(f"Cubeを保存しました: {path}", 5000)

    @staticmethod
    def _cube_math_safe_filename(label: str) -> str:
        text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(label or "cube_math_result")).strip(" .")
        return (text or "cube_math_result")[:160]
