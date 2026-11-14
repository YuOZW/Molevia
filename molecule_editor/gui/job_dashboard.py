from __future__ import annotations

"""リモートジョブダッシュボード dialog.

Stage 14 connects the Stage 13 remote-job core to a GUI surface.  The dialog is
safe to instantiate with MockRemoteTransport for tests; real SSH remains an
explicit user action through SubprocessSshTransport.
"""

from pathlib import Path
from typing import Callable, Iterable

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.remote_jobs import RemoteJobState
from molecule_editor.core.remote_profiles import RemoteProfile, default_remote_profile
from molecule_editor.core.remote_transport import RemoteTransport, SubprocessSshTransport
from molecule_editor.gui.app_icon import apply_app_icon
from molecule_editor.gui.job_dashboard_model import JobDashboardModel
from molecule_editor.gui.job_log_panel import JobLogPanel
from molecule_editor.core.job_dashboard_integration import discover_output_candidates
from molecule_editor.gui.job_result_importer import make_import_plan
from molecule_editor.gui.message_boxes import modal_dialogs_suppressed, safe_warning

TransportFactory = Callable[[], RemoteTransport]


class RemoteJobDashboardDialog(QtWidgets.QDialog):
    resultFilesReady = QtCore.Signal(list)

    HEADERS = ["状態", "名前", "プログラム", "プロファイル", "スケジューラ", "ジョブID", "経過", "リモートディレクトリ", "メッセージ"]

    def __init__(
        self,
        model: JobDashboardModel | None = None,
        profiles: Iterable[RemoteProfile] | None = None,
        transport_factory: TransportFactory | None = None,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.setWindowTitle("リモートジョブダッシュボード")
        self.resize(980, 620)
        self.model = model or JobDashboardModel.from_store()
        self.profiles = {profile.name: profile for profile in (profiles or [default_remote_profile()])}
        self.transport_factory = transport_factory or SubprocessSshTransport
        self._download_dir = Path.home() / "Molevia_remote_results"

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(8)

        filter_row = QtWidgets.QHBoxLayout()
        self.program_filter_combo = QtWidgets.QComboBox()
        self.program_filter_combo.addItems(["", "gaussian", "xtb", "psi4", "lammps"])
        self.status_filter_combo = QtWidgets.QComboBox()
        self.status_filter_combo.addItem("")
        from molecule_editor.core.remote_jobs import RemoteJobStatus

        for status in RemoteJobStatus:
            self.status_filter_combo.addItem(status.value)
        self.text_filter_edit = QtWidgets.QLineEdit()
        self.text_filter_edit.setPlaceholderText("絞り込み文字列")
        self.include_archived_check = QtWidgets.QCheckBox("アーカイブも表示")
        self.auto_refresh_check = QtWidgets.QCheckBox("自動更新")
        self.auto_refresh_spin = QtWidgets.QSpinBox()
        self.auto_refresh_spin.setRange(5, 3600)
        self.auto_refresh_spin.setValue(60)
        for label, widget in [("プログラム", self.program_filter_combo), ("状態", self.status_filter_combo), ("文字列", self.text_filter_edit)]:
            filter_row.addWidget(QtWidgets.QLabel(label))
            filter_row.addWidget(widget)
        filter_row.addWidget(self.include_archived_check)
        filter_row.addWidget(self.auto_refresh_check)
        filter_row.addWidget(QtWidgets.QLabel("秒"))
        filter_row.addWidget(self.auto_refresh_spin)
        outer.addLayout(filter_row)

        toolbar = QtWidgets.QHBoxLayout()
        self.refresh_button = QtWidgets.QPushButton("更新")
        self.tail_button = QtWidgets.QPushButton("ログ末尾を表示")
        self.cancel_button = QtWidgets.QPushButton("停止")
        self.download_button = QtWidgets.QPushButton("結果を回収")
        self.open_button = QtWidgets.QPushButton("結果を開く")
        self.duplicate_button = QtWidgets.QPushButton("複製")
        self.resubmit_button = QtWidgets.QPushButton("再投入用に複製")
        self.archive_button = QtWidgets.QPushButton("アーカイブ")
        self.delete_button = QtWidgets.QPushButton("削除")
        for button in [self.refresh_button, self.tail_button, self.cancel_button, self.download_button, self.open_button, self.duplicate_button, self.resubmit_button, self.archive_button, self.delete_button]:
            toolbar.addWidget(button)
        toolbar.addStretch(1)
        outer.addLayout(toolbar)

        self._auto_refresh_timer = QtCore.QTimer(self)
        self._auto_refresh_timer.timeout.connect(self.refresh_all_visible_statuses)

        self.table = QtWidgets.QTableWidget(0, len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        outer.addWidget(self.table, 2)

        self.log_panel = JobLogPanel()
        outer.addWidget(self.log_panel, 1)

        self.status_label = QtWidgets.QLabel("準備完了")
        self.status_label.setWordWrap(True)
        outer.addWidget(self.status_label)

        close = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.close)
        outer.addWidget(close)

        self.refresh_button.clicked.connect(self.refresh_selected_status)
        self.tail_button.clicked.connect(self.tail_selected_log)
        self.cancel_button.clicked.connect(self.cancel_selected_job)
        self.download_button.clicked.connect(self.download_selected_results)
        self.open_button.clicked.connect(self.open_selected_results)
        self.duplicate_button.clicked.connect(self.duplicate_selected_job)
        self.resubmit_button.clicked.connect(self.resubmit_selected_job)
        self.archive_button.clicked.connect(self.archive_selected_job)
        self.delete_button.clicked.connect(self.delete_selected_job)
        self.program_filter_combo.currentTextChanged.connect(lambda _text: self.reload())
        self.status_filter_combo.currentTextChanged.connect(lambda _text: self.reload())
        self.text_filter_edit.textChanged.connect(lambda _text: self.reload())
        self.include_archived_check.toggled.connect(lambda _checked: self.reload())
        self.auto_refresh_check.toggled.connect(self._set_auto_refresh_enabled)
        self.auto_refresh_spin.valueChanged.connect(lambda _v: self._set_auto_refresh_enabled(self.auto_refresh_check.isChecked()))
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.reload()

    def add_or_update_job(self, state: RemoteJobState) -> None:
        self.model.upsert(state)
        self.reload()

    def reload(self) -> None:
        self.model.load()
        rows = self.model.rows(program=self.program_filter_combo.currentText(), status=self.status_filter_combo.currentText() or None, text=self.text_filter_edit.text(), include_archived=self.include_archived_check.isChecked())
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            values = [row.status, row.job_name, row.program, row.profile, row.scheduler, row.remote_job_id, row.elapsed, row.remote_dir, row.last_message]
            for c, value in enumerate(values):
                item = QtWidgets.QTableWidgetItem(value)
                item.setData(QtCore.Qt.ItemDataRole.UserRole, row.job_uuid)
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        self._update_buttons()

    def selected_job_uuid(self) -> str:
        selected = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not selected:
            return ""
        item = self.table.item(selected[0].row(), 0)
        return str(item.data(QtCore.Qt.ItemDataRole.UserRole) or "") if item else ""

    def selected_state(self) -> RemoteJobState | None:
        uuid = self.selected_job_uuid()
        return self.model.get(uuid) if uuid else None

    def selected_profile(self) -> RemoteProfile | None:
        state = self.selected_state()
        if state is None:
            return None
        return self.profiles.get(state.profile_name) or next(iter(self.profiles.values()), None)

    def _transport(self) -> RemoteTransport:
        return self.transport_factory()

    def _update_buttons(self) -> None:
        has_selection = self.selected_state() is not None
        for button in [self.refresh_button, self.tail_button, self.cancel_button, self.download_button, self.open_button, self.duplicate_button, self.resubmit_button, self.archive_button, self.delete_button]:
            button.setEnabled(has_selection)

    def refresh_selected_status(self) -> None:
        state = self.selected_state()
        profile = self.selected_profile()
        if state is None or profile is None:
            return
        updated = self.model.refresh_status(state.job_uuid, profile, self._transport())
        self.status_label.setText(f"状態を更新しました: {updated.status.value if updated else ''}")
        self.reload()

    def tail_selected_log(self) -> None:
        state = self.selected_state()
        profile = self.selected_profile()
        if state is None or profile is None:
            return
        text = self.model.tail_log(state.job_uuid, profile, self._transport(), lines=120)
        self.log_panel.set_log_text(text)
        self.status_label.setText("リモートログ末尾を更新しました")

    def cancel_selected_job(self) -> None:
        state = self.selected_state()
        profile = self.selected_profile()
        if state is None or profile is None:
            return
        updated = self.model.cancel(state.job_uuid, profile, self._transport())
        self.status_label.setText(f"停止を要求しました: {updated.status.value if updated else ''}")
        self.reload()

    def download_selected_results(self) -> None:
        state = self.selected_state()
        profile = self.selected_profile()
        if state is None or profile is None:
            return
        directory = QtWidgets.QFileDialog.getExistingDirectory(self, "結果の回収先", str(self._download_dir))
        if not directory:
            return
        files = self.model.download(state.job_uuid, profile, self._transport(), directory)
        plan = make_import_plan(files, program_id=state.program_id)
        self.status_label.setText(f"{len(files)} 個のファイルを回収しました（Moleviaで読込可能: {len(plan.loadable_files)} 個）")
        self.reload()

    def open_selected_results(self) -> None:
        state = self.selected_state()
        if state is None:
            return
        files = list(state.downloaded_files)
        if not files and state.local_result_dir:
            plan = discover_output_candidates(state.local_result_dir, program_id=state.program_id)
        else:
            plan = make_import_plan(files, program_id=state.program_id)
        if not plan.has_loadable_files:
            safe_warning(self, "結果を開く", "読み込み可能な回収済みファイルがありません。")
            return
        self.resultFilesReady.emit(list(plan.loadable_files))
        state.mark_imported(plan.loadable_files)
        self.model.upsert(state)
        self.status_label.setText("結果の取り込みを要求しました")
        self.reload()

    def duplicate_selected_job(self) -> None:
        state = self.selected_state()
        if state is None:
            return
        self.model.duplicate(state.job_uuid)
        self.reload()

    def resubmit_selected_job(self) -> None:
        state = self.selected_state()
        if state is None:
            return
        self.model.resubmit_clone(state.job_uuid)
        self.status_label.setText("再投入用の新しい複製を作成しました。現在の入力内容で投入するには「計算をセットアップ」を開いてください。")
        self.reload()

    def archive_selected_job(self) -> None:
        state = self.selected_state()
        if state is None:
            return
        self.model.archive(state.job_uuid, True)
        self.reload()

    def delete_selected_job(self) -> None:
        state = self.selected_state()
        if state is None:
            return
        if not modal_dialogs_suppressed():
            if QtWidgets.QMessageBox.question(self, "削除", f"ジョブ履歴を削除しますか？\n{state.job_name}") != QtWidgets.QMessageBox.StandardButton.Yes:
                return
        self.model.delete(state.job_uuid)
        self.reload()

    def _set_auto_refresh_enabled(self, enabled: bool) -> None:
        if enabled:
            self._auto_refresh_timer.start(self.auto_refresh_spin.value() * 1000)
        else:
            self._auto_refresh_timer.stop()

    def refresh_all_visible_statuses(self) -> None:
        uuids = []
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is not None:
                uuids.append(str(item.data(QtCore.Qt.ItemDataRole.UserRole) or ""))
        transport = self._transport()
        for uuid in uuids:
            state = self.model.get(uuid)
            if state is None or state.is_terminal:
                continue
            profile = self.profiles.get(state.profile_name)
            if profile is not None:
                self.model.refresh_status(uuid, profile, transport)
        self.reload()

# Backward-compatible public name used by GUI smoke tests and older plugins.
JobDashboardDialog = RemoteJobDashboardDialog
