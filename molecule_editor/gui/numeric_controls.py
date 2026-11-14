from __future__ import annotations

from typing import Optional

from PySide6 import QtCore, QtWidgets


class NoWheelComboBox(QtWidgets.QComboBox):
    """Combo box that does not change value on mouse-wheel events."""

    def wheelEvent(self, event) -> None:  # type: ignore[override]
        event.ignore()


class StableComboBox(NoWheelComboBox):
    """Combo box variant used for Molevia view/toolbar controls.

    QVTKRenderWindowInteractor can keep stale button/last-position state after
    popup-like Qt widgets are opened and closed.  A normal QComboBox popup is
    not a QMenu, so the menu-specific VTK reset path does not run for it.  This
    subclass lets the main window reset the VTK interaction state around combo
    popups and applies selections after the popup event has settled, which makes
    one-click item selection more reliable on Windows/Qt builds.
    """

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self._popup_reset_callback = None
        self.setMaxVisibleItems(20)
        try:
            self.view().setMouseTracking(True)
        except Exception:
            pass

    def set_popup_reset_callback(self, callback) -> None:  # noqa: ANN001
        self._popup_reset_callback = callback

    def _reset_popup_interaction(self) -> None:
        callback = self._popup_reset_callback
        if callback is None:
            return
        try:
            callback()
        except Exception:
            pass

    def showPopup(self) -> None:  # type: ignore[override]
        self._reset_popup_interaction()
        super().showPopup()

    def hidePopup(self) -> None:  # type: ignore[override]
        super().hidePopup()
        self._reset_popup_interaction()
        QtCore.QTimer.singleShot(0, self._reset_popup_interaction)


class NoWheelSpinBox(QtWidgets.QSpinBox):
    """Integer spin box that ignores mouse-wheel events."""

    def wheelEvent(self, event) -> None:  # type: ignore[override]
        event.ignore()


class NoWheelDoubleSpinBox(QtWidgets.QDoubleSpinBox):
    """Floating-point spin box that ignores mouse-wheel events."""

    def wheelEvent(self, event) -> None:  # type: ignore[override]
        event.ignore()


class NoWheelSlider(QtWidgets.QSlider):
    """Slider that ignores mouse-wheel events."""

    def wheelEvent(self, event) -> None:  # type: ignore[override]
        event.ignore()


def disable_wheel(widget: QtWidgets.QWidget) -> QtWidgets.QWidget:
    """Mark a widget as wheel-protected for windows that use an event filter."""

    widget.setProperty("molevia_ignore_wheel", True)
    return widget


class NumericSpinSlider(QtWidgets.QWidget):
    """Reusable spin-box + horizontal-slider control.

    This widget centralizes the synchronization pattern that is used throughout
    Molevia for numeric settings.  The spin box is the authoritative value.  The
    slider follows it without recursive signal storms, and slider operations
    update the spin box before emitting this widget's ``valueChanged`` signal.
    
    Parameters
    ----------
    spinbox:
        Existing QSpinBox/QDoubleSpinBox to wrap.  If omitted, a no-wheel spin
        box is created from the numeric parameters.
    integer:
        Force integer behavior when a spin box is created.  Existing QSpinBox
        instances are detected automatically.
    slider_factor:
        Scale factor used to map floating-point values to integral QSlider
        positions.  For example, 100 maps 0.01 increments exactly.
    slider_min, slider_max:
        Optional slider value range.  Defaults to the spin-box range.
    """

    valueChanged = QtCore.Signal(float)

    def __init__(
        self,
        *,
        spinbox: Optional[QtWidgets.QAbstractSpinBox] = None,
        minimum: float = 0.0,
        maximum: float = 100.0,
        value: float = 0.0,
        decimals: int = 2,
        step: float = 1.0,
        integer: bool = False,
        suffix: str = "",
        slider_min: Optional[float] = None,
        slider_max: Optional[float] = None,
        slider_factor: Optional[float] = None,
        disable_mouse_wheel: bool = True,
        parent: Optional[QtWidgets.QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._syncing = False

        if spinbox is None:
            if integer:
                created_spin = NoWheelSpinBox(self) if disable_mouse_wheel else QtWidgets.QSpinBox(self)
                created_spin.setRange(int(round(minimum)), int(round(maximum)))
                created_spin.setSingleStep(max(1, int(round(step))))
                created_spin.setValue(int(round(value)))
            else:
                created_spin = NoWheelDoubleSpinBox(self) if disable_mouse_wheel else QtWidgets.QDoubleSpinBox(self)
                created_spin.setRange(float(minimum), float(maximum))
                created_spin.setDecimals(int(decimals))
                created_spin.setSingleStep(float(step))
                created_spin.setValue(float(value))
            spinbox = created_spin
        elif disable_mouse_wheel:
            disable_wheel(spinbox)

        if suffix and hasattr(spinbox, "setSuffix"):
            spinbox.setSuffix(suffix)  # type: ignore[attr-defined]
        if hasattr(spinbox, "setKeyboardTracking"):
            spinbox.setKeyboardTracking(False)  # type: ignore[attr-defined]

        self.spinbox = spinbox
        self._integer = isinstance(spinbox, QtWidgets.QSpinBox) and not isinstance(spinbox, QtWidgets.QDoubleSpinBox)
        self._slider_min = float(slider_min if slider_min is not None else self._spin_minimum())
        self._slider_max = float(slider_max if slider_max is not None else self._spin_maximum())
        if slider_factor is None:
            if self._integer:
                slider_factor = 1.0
            else:
                decimal_count = int(getattr(spinbox, "decimals", lambda: int(decimals))())
                slider_factor = float(10 ** max(0, min(decimal_count, 6)))
        self._slider_factor = max(float(slider_factor), 1.0)

        self.slider = NoWheelSlider(QtCore.Qt.Orientation.Horizontal, self) if disable_mouse_wheel else QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal, self)
        if disable_mouse_wheel:
            disable_wheel(self.slider)
        self.slider.setRange(
            int(round(self._slider_min * self._slider_factor)),
            int(round(self._slider_max * self._slider_factor)),
        )
        self.slider.setValue(self._value_to_slider(self.value()))

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self.spinbox)
        layout.addWidget(self.slider, 1)

        self.spinbox.valueChanged.connect(self._on_spin_value_changed)  # type: ignore[attr-defined]
        self.slider.valueChanged.connect(self._on_slider_value_changed)

    def value(self) -> float:
        return float(self.spinbox.value())  # type: ignore[attr-defined]

    def setValue(self, value: float) -> None:
        if self._integer:
            self.spinbox.setValue(int(round(value)))  # type: ignore[attr-defined]
        else:
            self.spinbox.setValue(float(value))  # type: ignore[attr-defined]

    def setRange(self, minimum: float, maximum: float, *, slider_min: Optional[float] = None, slider_max: Optional[float] = None) -> None:
        if self._integer:
            self.spinbox.setRange(int(round(minimum)), int(round(maximum)))  # type: ignore[attr-defined]
        else:
            self.spinbox.setRange(float(minimum), float(maximum))  # type: ignore[attr-defined]
        self._slider_min = float(slider_min if slider_min is not None else minimum)
        self._slider_max = float(slider_max if slider_max is not None else maximum)
        self.slider.setRange(
            int(round(self._slider_min * self._slider_factor)),
            int(round(self._slider_max * self._slider_factor)),
        )
        self._sync_slider_from_value(self.value())

    def _spin_minimum(self) -> float:
        return float(self.spinbox.minimum())  # type: ignore[attr-defined]

    def _spin_maximum(self) -> float:
        return float(self.spinbox.maximum())  # type: ignore[attr-defined]

    def _value_to_slider(self, value: float) -> int:
        value = max(self._slider_min, min(self._slider_max, float(value)))
        return int(round(value * self._slider_factor))

    def _slider_to_value(self, position: int) -> float:
        value = float(position) / self._slider_factor
        value = max(self._spin_minimum(), min(self._spin_maximum(), value))
        if self._integer:
            return float(int(round(value)))
        return value

    def _sync_slider_from_value(self, value: float) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(self._value_to_slider(value))
        self.slider.blockSignals(False)

    def _on_spin_value_changed(self, value) -> None:  # noqa: ANN001
        if self._syncing:
            return
        self._syncing = True
        try:
            v = float(value)
            self._sync_slider_from_value(v)
        finally:
            self._syncing = False
        self.valueChanged.emit(float(self.spinbox.value()))  # type: ignore[attr-defined]

    def _on_slider_value_changed(self, position: int) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            value = self._slider_to_value(position)
            # Keep spinbox signals enabled so existing call sites that connect
            # directly to spinbox.valueChanged continue to behave as before.
            # The internal _syncing guard prevents a recursive second update.
            if self._integer:
                self.spinbox.setValue(int(round(value)))  # type: ignore[attr-defined]
            else:
                self.spinbox.setValue(float(value))  # type: ignore[attr-defined]
            self._sync_slider_from_value(float(self.spinbox.value()))  # type: ignore[attr-defined]
        finally:
            self._syncing = False
        self.valueChanged.emit(float(self.spinbox.value()))  # type: ignore[attr-defined]
