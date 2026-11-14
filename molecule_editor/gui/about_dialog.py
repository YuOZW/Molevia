from __future__ import annotations

from collections.abc import Callable
from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.core.system_information import system_information_text
from molecule_editor.gui.app_icon import apply_app_icon, load_app_icon
from molecule_editor.version import APP_DISPLAY_NAME, APP_NAME, APP_VERSION_LABEL


class AboutMoleviaDialog(QtWidgets.QDialog):
    def __init__(self, parent: QtWidgets.QWidget | None = None, *, open_help_topic: Callable[[str], None] | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("aboutMoleviaDialog")
        self.setWindowTitle(f"{APP_NAME}について")
        self.setModal(True)
        self.setMinimumWidth(500)
        apply_app_icon(self)
        self._open_help_topic = open_help_topic

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 20)
        root.setSpacing(16)
        header = QtWidgets.QHBoxLayout()
        icon_label = QtWidgets.QLabel(self)
        icon_label.setObjectName("aboutMoleviaIcon")
        icon = load_app_icon(QtWidgets.QApplication.instance())
        if not icon.isNull():
            icon_label.setPixmap(icon.pixmap(QtCore.QSize(72, 72)))
        icon_label.setFixedSize(80, 80)
        icon_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        header.addWidget(icon_label, 0, QtCore.Qt.AlignmentFlag.AlignTop)

        title_col = QtWidgets.QVBoxLayout()
        title = QtWidgets.QLabel(APP_NAME, self)
        title.setObjectName("aboutMoleviaTitle")
        font = QtGui.QFont(title.font())
        font.setPointSize(max(font.pointSize() + 8, 18)); font.setBold(True)
        title.setFont(font)
        version = QtWidgets.QLabel(APP_VERSION_LABEL, self)
        version.setObjectName("aboutMoleviaVersion")
        description = QtWidgets.QLabel("分子構造編集、計算化学結果解析、結晶構造可視化のためのデスクトップワークベンチです。", self)
        description.setWordWrap(True)
        title_col.addWidget(title); title_col.addWidget(version); title_col.addSpacing(6); title_col.addWidget(description)
        header.addLayout(title_col, 1)
        root.addLayout(header)
        root.addWidget(QtWidgets.QLabel("Moleviaへの貢献者", self))

        links = QtWidgets.QHBoxLayout()
        self.release_notes_button = QtWidgets.QPushButton("リリースノート", self)
        self.license_button = QtWidgets.QPushButton("ライセンスとサードパーティ情報", self)
        links.addWidget(self.release_notes_button); links.addWidget(self.license_button); links.addStretch(1)
        root.addLayout(links)
        self.copy_system_info_button = QtWidgets.QPushButton("システム情報をコピー", self)
        self.copy_system_info_button.setObjectName("aboutCopySystemInfoButton")
        root.addWidget(self.copy_system_info_button, 0, QtCore.Qt.AlignmentFlag.AlignLeft)
        self.copy_status_label = QtWidgets.QLabel("", self)
        self.copy_status_label.setWordWrap(True)
        root.addWidget(self.copy_status_label)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close, self)
        root.addWidget(buttons)

        self.release_notes_button.clicked.connect(lambda: self._show_help_topic("release_notes"))
        self.license_button.clicked.connect(lambda: self._show_help_topic("license_and_third_party"))
        self.copy_system_info_button.clicked.connect(self._copy_system_information)
        buttons.rejected.connect(self.reject)

    def _show_help_topic(self, topic_id: str) -> None:
        callback = self._open_help_topic
        if callback is None:
            return
        # Close the modal About dialog before opening the non-modal Help Center
        # so the newly opened product-information topic is immediately usable.
        self.accept()
        QtCore.QTimer.singleShot(0, lambda value=str(topic_id): callback(value))

    def _copy_system_information(self) -> None:
        clipboard = QtWidgets.QApplication.clipboard()
        if clipboard is None:
            self.copy_status_label.setText("システム情報をコピーできませんでした。")
            return
        clipboard.setText(system_information_text())
        self.copy_status_label.setText(f"{APP_DISPLAY_NAME} のシステム情報をクリップボードへコピーしました。")
