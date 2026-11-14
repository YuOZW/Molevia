from __future__ import annotations

"""Remote profile manager dialog."""

from dataclasses import replace
from pathlib import Path

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.remote_profiles import RemoteProfile, SchedulerType, load_remote_profiles
from molecule_editor.gui.app_icon import apply_app_icon
from molecule_editor.gui.file_dialogs import get_open_file_name, get_save_file_name
from molecule_editor.gui.remote_profile_dialog_model import RemoteProfileManagerModel


class RemoteProfileManagerDialog(QtWidgets.QDialog):
    profilesChanged = QtCore.Signal(list)

    def __init__(self, model: RemoteProfileManagerModel | None = None, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.setWindowTitle("リモートプロファイル管理")
        self.resize(980, 650)
        self.model = model or RemoteProfileManagerModel()
        self._current_name = ""
        self._building = False

        outer = QtWidgets.QHBoxLayout(self)
        left = QtWidgets.QVBoxLayout()
        self.profile_list = QtWidgets.QListWidget()
        left.addWidget(self.profile_list, 1)
        row = QtWidgets.QHBoxLayout()
        self.add_button = QtWidgets.QPushButton("追加")
        self.duplicate_button = QtWidgets.QPushButton("複製")
        self.remove_button = QtWidgets.QPushButton("削除")
        row.addWidget(self.add_button)
        row.addWidget(self.duplicate_button)
        row.addWidget(self.remove_button)
        left.addLayout(row)
        outer.addLayout(left, 1)

        right = QtWidgets.QVBoxLayout()
        form_box = QtWidgets.QGroupBox("プロファイル")
        form = QtWidgets.QFormLayout(form_box)
        self.name_edit = QtWidgets.QLineEdit()
        self.host_edit = QtWidgets.QLineEdit()
        self.user_edit = QtWidgets.QLineEdit()
        self.port_spin = QtWidgets.QSpinBox(); self.port_spin.setRange(1, 65535); self.port_spin.setValue(22)
        self.workdir_edit = QtWidgets.QLineEdit()
        self.scheduler_combo = QtWidgets.QComboBox(); self.scheduler_combo.addItems([item.value for item in SchedulerType])
        self.queue_edit = QtWidgets.QLineEdit()
        self.partition_edit = QtWidgets.QLineEdit()
        self.account_edit = QtWidgets.QLineEdit()
        self.cores_spin = QtWidgets.QSpinBox(); self.cores_spin.setRange(1, 4096)
        self.memory_spin = QtWidgets.QSpinBox(); self.memory_spin.setRange(1, 1024)
        self.walltime_edit = QtWidgets.QLineEdit()
        for label, widget in [
            ("名前", self.name_edit), ("ホスト", self.host_edit), ("ユーザー", self.user_edit), ("ポート", self.port_spin),
            ("リモート作業ディレクトリ", self.workdir_edit), ("スケジューラ", self.scheduler_combo), ("キュー", self.queue_edit),
            ("パーティション", self.partition_edit), ("アカウント", self.account_edit), ("コア数", self.cores_spin),
            ("メモリ GB", self.memory_spin), ("実行時間上限", self.walltime_edit),
        ]:
            form.addRow(label, widget)
        right.addWidget(form_box)

        self.env_edit = QtWidgets.QPlainTextEdit(); self.env_edit.setPlaceholderText("module load gaussian\nmodule load xtb")
        right.addWidget(QtWidgets.QLabel("環境設定コマンド"))
        right.addWidget(self.env_edit, 1)

        self.commands_edit = QtWidgets.QPlainTextEdit()
        self.commands_edit.setPlaceholderText("gaussian=g16 < {input} > {log}\nxtb=xtb {input} --opt > {log}")
        right.addWidget(QtWidgets.QLabel("プログラム実行コマンド（program=template形式）"))
        right.addWidget(self.commands_edit, 1)

        self.validation_edit = QtWidgets.QPlainTextEdit(); self.validation_edit.setReadOnly(True)
        right.addWidget(QtWidgets.QLabel("検証結果"))
        right.addWidget(self.validation_edit, 1)

        bottom = QtWidgets.QHBoxLayout()
        self.apply_button = QtWidgets.QPushButton("適用")
        self.import_button = QtWidgets.QPushButton("JSON読込...")
        self.export_button = QtWidgets.QPushButton("JSON保存...")
        self.close_button = QtWidgets.QPushButton("閉じる")
        for button in [self.apply_button, self.import_button, self.export_button]:
            bottom.addWidget(button)
        bottom.addStretch(1)
        bottom.addWidget(self.close_button)
        right.addLayout(bottom)
        outer.addLayout(right, 2)

        self.profile_list.currentTextChanged.connect(self._load_profile_to_form)
        self.add_button.clicked.connect(self._add_profile)
        self.duplicate_button.clicked.connect(self._duplicate_profile)
        self.remove_button.clicked.connect(self._remove_profile)
        self.apply_button.clicked.connect(self._apply_form)
        self.import_button.clicked.connect(self._import_json)
        self.export_button.clicked.connect(self._export_json)
        self.close_button.clicked.connect(self.accept)
        self._reload_list()

    def profiles(self) -> list[RemoteProfile]:
        return list(self.model.profiles)

    def _reload_list(self, select: str = "") -> None:
        self._building = True
        self.profile_list.clear()
        for name in self.model.names():
            self.profile_list.addItem(name)
        self._building = False
        target = select or (self.model.names()[0] if self.model.names() else "")
        if target:
            items = self.profile_list.findItems(target, QtCore.Qt.MatchFlag.MatchExactly)
            if items:
                self.profile_list.setCurrentItem(items[0])

    def _load_profile_to_form(self, name: str) -> None:
        if self._building:
            return
        profile = self.model.get(name)
        if profile is None:
            return
        self._current_name = profile.name
        self.name_edit.setText(profile.name)
        self.host_edit.setText(profile.host)
        self.user_edit.setText(profile.user)
        self.port_spin.setValue(profile.port)
        self.workdir_edit.setText(profile.remote_workdir)
        self.scheduler_combo.setCurrentText(profile.scheduler.value)
        self.queue_edit.setText(profile.queue)
        self.partition_edit.setText(profile.partition)
        self.account_edit.setText(profile.account)
        self.cores_spin.setValue(profile.cores)
        self.memory_spin.setValue(profile.memory_gb)
        self.walltime_edit.setText(profile.walltime)
        self.env_edit.setPlainText("\n".join(profile.environment_lines))
        self.commands_edit.setPlainText("\n".join(f"{k}={v}" for k, v in profile.program_commands.items()))
        self._show_validation(profile)

    def _form_profile(self) -> RemoteProfile:
        commands: dict[str, str] = {}
        for line in self.commands_edit.toPlainText().splitlines():
            if not line.strip() or "=" not in line:
                continue
            key, value = line.split("=", 1)
            commands[key.strip()] = value.strip()
        return RemoteProfile(
            name=self.name_edit.text().strip() or "remote",
            host=self.host_edit.text().strip(),
            user=self.user_edit.text().strip(),
            port=self.port_spin.value(),
            remote_workdir=self.workdir_edit.text().strip() or "~/molevia_jobs",
            scheduler=SchedulerType(self.scheduler_combo.currentText()),
            queue=self.queue_edit.text().strip(),
            partition=self.partition_edit.text().strip(),
            account=self.account_edit.text().strip(),
            cores=self.cores_spin.value(),
            memory_gb=self.memory_spin.value(),
            walltime=self.walltime_edit.text().strip() or "24:00:00",
            environment_lines=tuple(self.env_edit.toPlainText().splitlines()),
            program_commands=commands,
        )

    def _show_validation(self, profile: RemoteProfile) -> None:
        result = self.model.validate(profile)
        self.validation_edit.setPlainText(result.message() or "OK")

    def _apply_form(self) -> None:
        profile = self._form_profile()
        if self._current_name and self._current_name != profile.name:
            self.model.remove(self._current_name)
        self.model.upsert(profile)
        self._current_name = profile.name
        self.profilesChanged.emit(self.profiles())
        self._reload_list(profile.name)
        self._show_validation(profile)

    def _add_profile(self) -> None:
        profile = RemoteProfile(name="new_profile", host="", scheduler=SchedulerType.SLURM)
        i = 2
        while self.model.get(profile.name) is not None:
            profile = replace(profile, name=f"new_profile_{i}")
            i += 1
        self.model.upsert(profile)
        self._reload_list(profile.name)

    def _duplicate_profile(self) -> None:
        name = self.profile_list.currentItem().text() if self.profile_list.currentItem() else ""
        clone = self.model.duplicate(name)
        if clone is not None:
            self._reload_list(clone.name)

    def _remove_profile(self) -> None:
        name = self.profile_list.currentItem().text() if self.profile_list.currentItem() else ""
        if name and self.model.remove(name):
            self.profilesChanged.emit(self.profiles())
            self._reload_list()

    def _import_json(self) -> None:
        path, _ = get_open_file_name(
            self,
            title="リモートプロファイルを読み込み",
            file_filter="JSON (*.json)",
        )
        if not path:
            return
        self.model = RemoteProfileManagerModel(load_remote_profiles(path))
        self.profilesChanged.emit(self.profiles())
        self._reload_list()

    def _export_json(self) -> None:
        path, _ = get_save_file_name(
            self,
            title="リモートプロファイルを保存",
            suggested_name="remote_profiles.json",
            file_filter="JSON (*.json)",
        )
        if not path:
            return
        self.model.save(Path(path))


__all__ = ["RemoteProfileManagerDialog"]
