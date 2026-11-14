from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Callable

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.preferences import MoleviaPreferences
from molecule_editor.core.preferences_exchange import PreferencesImportError, export_preferences_file, import_preferences_file
from molecule_editor.gui.app_icon import apply_app_icon
from molecule_editor.gui.file_dialogs import get_open_file_name, get_save_file_name
from molecule_editor.gui.preferences.pages import (
    AdvancedPage, BuilderPage, CrystalPage, FilePage, GeneralPage, OutputPage, ProgramPage, RemotePage, ShortcutPage, VisualPage, VolumePage,
)


class PreferencesDialog(QtWidgets.QDialog):
    """Category-based Preferences editor with atomic Apply/Cancel semantics."""

    preferencesApplied = QtCore.Signal(object)

    def __init__(self, preferences: MoleviaPreferences, parent=None, *, apply_callback: Callable[[MoleviaPreferences], None] | None = None) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.setWindowTitle("環境設定")
        self.resize(920, 680)
        self._applied = preferences.normalized()
        self._apply_callback = apply_callback
        self._dirty = False

        root = QtWidgets.QVBoxLayout(self)
        search_row = QtWidgets.QHBoxLayout(); search_row.addWidget(QtWidgets.QLabel("設定を検索")); self.search_edit = QtWidgets.QLineEdit(); self.search_edit.setPlaceholderText("例: XRD, Gaussian, ズーム"); search_row.addWidget(self.search_edit, 1); root.addLayout(search_row)
        body = QtWidgets.QSplitter(); self.category_list = QtWidgets.QListWidget(); self.category_list.setMaximumWidth(210); self.stack = QtWidgets.QStackedWidget(); body.addWidget(self.category_list); body.addWidget(self.stack); body.setStretchFactor(1,1); root.addWidget(body,1)

        self.pages = [
            GeneralPage(self._applied.general), FilePage(self._applied.file_loading), VisualPage(self._applied.visual),
            BuilderPage(self._applied.builder), ProgramPage(self._applied.program_paths), RemotePage(self._applied.remote_defaults),
            VolumePage(self._applied.volume_defaults), CrystalPage(self._applied.crystal_display), OutputPage(self._applied.visual_output),
            ShortcutPage(self._applied.shortcuts), AdvancedPage((self._applied.general, self._applied.volume_defaults, self._applied.advanced)),
        ]
        for page in self.pages:
            item = QtWidgets.QListWidgetItem(page.title); item.setData(QtCore.Qt.ItemDataRole.UserRole, page.page_id); self.category_list.addItem(item); self.stack.addWidget(page); page.changed.connect(self._mark_dirty)
        self.category_list.currentRowChanged.connect(self.stack.setCurrentIndex); self.category_list.setCurrentRow(0); self.search_edit.textChanged.connect(self._filter_pages)
        advanced_page = next(page for page in self.pages if page.page_id == "advanced")
        advanced_page.diagnosticsRequested.connect(self._open_diagnostics)
        advanced_page.resetUiStateRequested.connect(self._reset_saved_ui_state)

        utility = QtWidgets.QHBoxLayout(); self.import_button=QtWidgets.QPushButton("設定を読み込む..."); self.export_button=QtWidgets.QPushButton("設定を書き出す..."); self.reset_all_button=QtWidgets.QPushButton("すべて初期値に戻す"); utility.addWidget(self.import_button); utility.addWidget(self.export_button); utility.addWidget(self.reset_all_button); utility.addStretch(1); root.addLayout(utility)
        self.import_button.clicked.connect(self._import_preferences); self.export_button.clicked.connect(self._export_preferences); self.reset_all_button.clicked.connect(self._reset_all)

        self.buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel | QtWidgets.QDialogButtonBox.StandardButton.Apply)
        self.apply_button = self.buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Apply); self.apply_button.setEnabled(False); root.addWidget(self.buttons)
        self.buttons.accepted.connect(self._accept); self.buttons.rejected.connect(self.reject); self.apply_button.clicked.connect(self.apply_changes)

    def current_preferences(self) -> MoleviaPreferences:
        by_id={page.page_id:page for page in self.pages}
        advanced = by_id["advanced"]
        general = replace(by_id["general"].value(), vtk_prewarm_policy=advanced.vtk_prewarm_policy())
        volume = replace(by_id["volume_defaults"].value(), memory_warning_mib=advanced.memory_warning_mib())
        return replace(
            self._applied,
            general=general, file_loading=by_id["file_loading"].value(), visual=by_id["visual"].value(),
            builder=by_id["builder"].value(), program_paths=by_id["program_paths"].value(), remote_defaults=by_id["remote_defaults"].value(),
            volume_defaults=volume, crystal_display=by_id["crystal_display"].value(),
            visual_output=by_id["visual_output"].value(), shortcuts=by_id["shortcuts"].value(), advanced=advanced.value(),
        ).normalized()

    def _mark_dirty(self, *args) -> None:
        self._dirty=True; self.apply_button.setEnabled(True)

    def apply_changes(self) -> bool:
        try:
            preferences=self.current_preferences()
            if self._apply_callback is not None: self._apply_callback(preferences)
            self._applied=preferences; self._dirty=False; self.apply_button.setEnabled(False); self.preferencesApplied.emit(preferences); return True
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self,"環境設定",f"設定を適用できません。\n\n{exc}"); return False

    def _accept(self) -> None:
        if (not self._dirty) or self.apply_changes(): self.accept()

    def _filter_pages(self, text: str) -> None:
        query=str(text).strip().lower(); first_visible=-1
        for row,page in enumerate(self.pages):
            visible=(not query) or all(token in page.search_text() for token in query.split())
            self.category_list.item(row).setHidden(not visible)
            if visible and first_visible < 0: first_visible=row
        if first_visible >= 0 and self.category_list.currentItem() and self.category_list.currentItem().isHidden(): self.category_list.setCurrentRow(first_visible)

    def _reset_all(self) -> None:
        answer=QtWidgets.QMessageBox.question(self,"環境設定を初期化","すべてのユーザー環境設定を既定値に戻します。\n最近使ったフォルダやウィンドウ状態などのUI履歴は変更しません。続行しますか？")
        if answer != QtWidgets.QMessageBox.StandardButton.Yes: return
        defaults=MoleviaPreferences()
        self._applied = defaults
        mapping={"general":defaults.general,"file_loading":defaults.file_loading,"visual":defaults.visual,"builder":defaults.builder,"program_paths":defaults.program_paths,"remote_defaults":defaults.remote_defaults,"volume_defaults":defaults.volume_defaults,"crystal_display":defaults.crystal_display,"visual_output":defaults.visual_output,"shortcuts":defaults.shortcuts,"advanced":(defaults.general,defaults.volume_defaults,defaults.advanced)}
        for page in self.pages: page.load(mapping[page.page_id])
        self._mark_dirty()

    def _open_diagnostics(self) -> None:
        owner = self.parentWidget()
        callback = getattr(owner, "show_support_diagnostics", None)
        if callable(callback):
            callback()
            return
        QtWidgets.QMessageBox.information(self, "診断情報", "診断情報はメインウィンドウの Help > 診断情報... から開けます。")

    def _reset_saved_ui_state(self) -> None:
        answer = QtWidgets.QMessageBox.question(
            self, "保存されたウィンドウ状態をリセット",
            "保存されたウィンドウ位置、splitter、workspace/tab状態を削除します。\n最近使ったファイルフォルダは保持します。続行しますか？",
        )
        if answer != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        from molecule_editor.config.ui_state import clear_saved_window_and_workspace_state
        clear_saved_window_and_workspace_state()
        QtWidgets.QMessageBox.information(self, "環境設定", "保存されたウィンドウ状態をリセットしました。次回起動時から既定レイアウトを使用します。")

    def _export_preferences(self) -> None:
        path,_=get_save_file_name(self,title="環境設定を書き出す",suggested_name="molevia_preferences.json",file_filter="Molevia Preferences (*.json);;すべてのファイル (*.*)")
        if not path:return
        if not Path(path).suffix:path += ".json"
        try: export_preferences_file(path,self.current_preferences())
        except Exception as exc: QtWidgets.QMessageBox.critical(self,"設定を書き出す",str(exc))

    def _import_preferences(self) -> None:
        path,_=get_open_file_name(self,title="環境設定を読み込む",file_filter="Molevia Preferences (*.json);;すべてのファイル (*.*)")
        if not path:return
        try: imported=import_preferences_file(path)
        except PreferencesImportError as exc: QtWidgets.QMessageBox.warning(self,"設定を読み込む",str(exc)); return
        self._applied = imported
        # Import is previewed in widgets first. Persistent state is not touched
        # until the user presses Apply/OK, making malformed/cancelled imports atomic.
        mapping={"general":imported.general,"file_loading":imported.file_loading,"visual":imported.visual,"builder":imported.builder,"program_paths":imported.program_paths,"remote_defaults":imported.remote_defaults,"volume_defaults":imported.volume_defaults,"crystal_display":imported.crystal_display,"visual_output":imported.visual_output,"shortcuts":imported.shortcuts,"advanced":(imported.general,imported.volume_defaults,imported.advanced)}
        for page in self.pages: page.load(mapping[page.page_id])
        self._mark_dirty()
