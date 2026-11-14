from __future__ import annotations

from typing import Optional

from PySide6 import QtCore, QtWidgets


class AnimationControlsWidget(QtWidgets.QGroupBox):
    """Reusable calculation-animation controls for trajectory-like results."""

    startRequested = QtCore.Signal()
    stopRequested = QtCore.Signal()
    settingsChanged = QtCore.Signal(str, bool, int)

    def __init__(self, title: str = "アニメーション", parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(title, parent)
        self._updating = False
        layout = QtWidgets.QFormLayout(self)
        self.toggle_button = QtWidgets.QPushButton("アニメーション開始")
        self.toggle_button.clicked.connect(self._toggle)
        layout.addRow(self.toggle_button)
        self.mode_combo = QtWidgets.QComboBox()
        self.mode_combo.addItem("1回", "once")
        self.mode_combo.addItem("ループ", "loop")
        self.mode_combo.addItem("往復", "pingpong")
        self.mode_combo.setCurrentIndex(1)
        self.mode_combo.currentIndexChanged.connect(lambda _i: self._emit_settings())
        layout.addRow("再生モード", self.mode_combo)
        self.reverse_box = QtWidgets.QCheckBox("逆再生")
        self.reverse_box.toggled.connect(lambda _checked: self._emit_settings())
        layout.addRow(self.reverse_box)
        self.speed_spin = QtWidgets.QSpinBox()
        self.speed_spin.setRange(1, 100)
        self.speed_spin.setValue(40)
        self.speed_spin.valueChanged.connect(lambda _value: self._emit_settings())
        layout.addRow("再生速度", self.speed_spin)

    def settings(self) -> tuple[str, bool, int]:
        return (str(self.mode_combo.currentData() or "loop"), bool(self.reverse_box.isChecked()), int(self.speed_spin.value()))

    def set_settings(self, mode: str, reverse: bool, speed: int) -> None:
        self._updating = True
        try:
            idx = self.mode_combo.findData(mode)
            if idx >= 0:
                self.mode_combo.setCurrentIndex(idx)
            self.reverse_box.setChecked(bool(reverse))
            self.speed_spin.setValue(max(1, min(100, int(speed))))
        finally:
            self._updating = False

    def set_running(self, running: bool) -> None:
        self.toggle_button.setProperty("running", bool(running))
        self.toggle_button.setText("アニメーション停止" if running else "アニメーション開始")

    def _toggle(self) -> None:
        self._emit_settings()
        if self.toggle_button.property("running"):
            self.stopRequested.emit()
        else:
            self.startRequested.emit()

    def _emit_settings(self) -> None:
        if self._updating:
            return
        mode, reverse, speed = self.settings()
        self.settingsChanged.emit(mode, reverse, speed)
