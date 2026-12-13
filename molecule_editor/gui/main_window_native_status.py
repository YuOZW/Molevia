from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from molecule_editor.gui.status_bar_utils import ensure_qstatus_bar


class MainWindowNativeStatusMixin:
    def _install_native_status_widget(self) -> None:
        from molecule_editor.native import backend_status_label, backend_status_tooltip, startup_status

        status_bar = ensure_qstatus_bar(self)
        status_bar.setSizeGripEnabled(False)
        st = startup_status()
        label = QtWidgets.QLabel(backend_status_label(st) if st is not None else "C++: 未確認", status_bar)
        label.setObjectName("nativeBackendStatusLabel")
        label.setToolTip(
            backend_status_tooltip(st) if st is not None
            else "3D表示の開始時、またはヘルプの「診断情報」で確認します。"
        )
        label.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        label.setMinimumWidth(104)
        label.setMaximumHeight(max(18, status_bar.sizeHint().height()))
        label.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        label.setStyleSheet("QLabel#nativeBackendStatusLabel { padding: 0 6px; }")
        self._native_status_label = label
        status_bar.addPermanentWidget(label, 0)

    def _refresh_native_status_widget(self) -> None:
        label = getattr(self, "_native_status_label", None)
        if label is None:
            return
        from molecule_editor.native import backend_status_label, backend_status_tooltip, status

        st = status(refresh=True)
        label.setText(backend_status_label(st))
        label.setToolTip(backend_status_tooltip(st))

    def show_native_acceleration_status(self) -> None:
        from molecule_editor.native import diagnostics_text

        self._refresh_native_status_widget()
        self._show_text_dialog("C++アクセラレーション状態", diagnostics_text(refresh=False))
