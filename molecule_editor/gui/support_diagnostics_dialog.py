from __future__ import annotations

from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.gui.app_icon import apply_app_icon


class SupportDiagnosticsDialog(QtWidgets.QDialog):
    """Consolidated user-facing support diagnostics.

    Individual diagnostic producers remain separate; this dialog only owns the
    presentation and copy/open-folder actions.
    """

    def __init__(
        self,
        parent: QtWidgets.QWidget | None = None,
        *,
        system_text: str,
        acceleration_text: str,
        settings_text: str,
        display_cache_text: str,
        gui_runtime_text: str,
        window_state_text: str,
        vtk_render_text: str,
        log_text: str,
        log_directory: str | Path,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("supportDiagnosticsDialog")
        self.setWindowTitle("診断情報")
        self.resize(860, 620)
        apply_app_icon(self)
        self._log_directory = Path(log_directory).expanduser()
        self._sections = (
            ("システム", str(system_text)),
            ("アクセラレーション", str(acceleration_text)),
            ("設定", str(settings_text)),
            ("描画キャッシュ", str(display_cache_text)),
            ("GUI・Qt", str(gui_runtime_text)),
            ("ウィンドウ", str(window_state_text)),
            ("VTK描画", str(vtk_render_text)),
            ("ログ", str(log_text)),
        )

        root = QtWidgets.QVBoxLayout(self)
        intro = QtWidgets.QLabel(
            "環境・設定に加えて、QtウィンドウやVTK描画の状態を確認できます。",
            self,
        )
        intro.setWordWrap(True)
        root.addWidget(intro)

        self.tabs = QtWidgets.QTabWidget(self)
        self.tabs.setObjectName("supportDiagnosticsTabs")
        for title, text in self._sections:
            editor = QtWidgets.QPlainTextEdit(self.tabs)
            editor.setReadOnly(True)
            editor.setPlainText(text)
            editor.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
            self.tabs.addTab(editor, title)
        root.addWidget(self.tabs, 1)

        row = QtWidgets.QHBoxLayout()
        self.copy_button = QtWidgets.QPushButton("診断情報をコピー", self)
        self.copy_button.setObjectName("supportDiagnosticsCopyButton")
        self.open_logs_button = QtWidgets.QPushButton("ログフォルダを開く", self)
        self.open_logs_button.setObjectName("supportDiagnosticsOpenLogsButton")
        close_button = QtWidgets.QPushButton("閉じる", self)
        row.addWidget(self.copy_button)
        row.addWidget(self.open_logs_button)
        row.addStretch(1)
        row.addWidget(close_button)
        root.addLayout(row)

        self.copy_button.clicked.connect(self.copy_all)
        self.open_logs_button.clicked.connect(self.open_log_directory)
        close_button.clicked.connect(self.accept)

    def copy_text(self) -> str:
        blocks = [f"## {title}\n{text.strip()}" for title, text in self._sections]
        return "\n\n".join(blocks).strip() + "\n"

    def copy_all(self) -> None:
        clipboard = QtGui.QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.copy_text())

    def open_log_directory(self) -> None:
        try:
            self._log_directory.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QtWidgets.QMessageBox.warning(self, "ログフォルダ", f"ログフォルダを準備できませんでした。\n{exc}")
            return
        url = QtCore.QUrl.fromLocalFile(str(self._log_directory))
        if not QtGui.QDesktopServices.openUrl(url):
            QtWidgets.QMessageBox.warning(self, "ログフォルダ", "ログフォルダを開けませんでした。")
