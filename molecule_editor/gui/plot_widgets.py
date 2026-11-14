from __future__ import annotations

import math
from typing import List, Optional, Tuple

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.gui.numeric_controls import NumericSpinSlider
from molecule_editor.gui.file_dialogs import get_save_file_name


def _text_color_for_rgb(rgb: tuple[float, float, float]) -> str:
    luminance = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
    return "#111111" if luminance > 0.55 else "#ffffff"

class SimplePlotWidget(QtWidgets.QWidget):
    """Small dependency-free interactive plot widget for job tools."""

    pointActivated = QtCore.Signal(object)

    def __init__(
        self,
        points: List[Tuple[float, float]],
        title: str,
        x_label: str,
        y_label: str,
        stems: bool = False,
        payloads: Optional[List[object]] = None,
        x_bounds_override: Optional[tuple[float, float]] = None,
        show_points: bool = True,
        point_selection_enabled: bool = True,
        parent: Optional[QtWidgets.QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.points = [(float(x), float(y)) for x, y in points if x is not None and y is not None]
        self.payloads = payloads or list(range(len(self.points)))
        if len(self.payloads) < len(self.points):
            self.payloads = self.payloads + [None] * (len(self.points) - len(self.payloads))
        self.title = title
        self.x_label = x_label
        self.y_label = y_label
        self.stems = stems
        self.show_points = bool(show_points)
        self.point_selection_enabled = bool(point_selection_enabled)
        self.selected_index = -1
        self.show_grid = True
        self._x_bounds_override = x_bounds_override
        self._view_bounds: Optional[tuple[float, float, float, float]] = None
        self._zoom_history: List[Optional[tuple[float, float, float, float]]] = []
        self._drag_button: Optional[QtCore.Qt.MouseButton] = None
        self._drag_start_pos: Optional[QtCore.QPointF] = None
        self._drag_current_pos: Optional[QtCore.QPointF] = None
        self._drag_start_bounds: Optional[tuple[float, float, float, float]] = None
        self.setMinimumSize(320, 240)
        self.setMouseTracking(True)

    def _plot_rect(self) -> QtCore.QRect:
        # Keep enough left margin for both the rotated y-axis label and
        # four-decimal tick labels.
        margin_left, margin_top, margin_right, margin_bottom = 118, 38, 24, 58
        return self.rect().adjusted(margin_left, margin_top, -margin_right, -margin_bottom)

    def _data_bounds(self) -> tuple[float, float, float, float]:
        if not self.points:
            return 0.0, 1.0, 0.0, 1.0
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        if self._x_bounds_override is not None:
            xmin, xmax = self._x_bounds_override
        else:
            xmin, xmax = min(xs), max(xs)
        ymin, ymax = min(ys), max(ys)
        if xmax == xmin:
            xmax = xmin + 1.0
        if ymax == ymin:
            pad = abs(ymax) * 0.1 + 1.0
            ymin -= pad
            ymax += pad
        else:
            pad = (ymax - ymin) * 0.08
            ymin -= pad
            ymax += pad
        return xmin, xmax, ymin, ymax

    def _bounds(self) -> tuple[float, float, float, float]:
        return self._view_bounds or self._data_bounds()

    def _push_zoom_history(self) -> None:
        state = self._view_bounds
        if self._zoom_history and self._zoom_history[-1] == state:
            return
        self._zoom_history.append(state)
        if len(self._zoom_history) > 200:
            self._zoom_history = self._zoom_history[-200:]

    def _set_bounds(self, bounds: tuple[float, float, float, float], push_history: bool = True) -> None:
        xmin, xmax, ymin, ymax = bounds
        if xmax <= xmin or ymax <= ymin:
            return
        if push_history:
            self._push_zoom_history()
        self._view_bounds = (float(xmin), float(xmax), float(ymin), float(ymax))
        self.update()

    def reset_zoom(self) -> None:
        if self._view_bounds is not None:
            self._push_zoom_history()
        self._view_bounds = None
        self.update()

    def undo_zoom(self) -> None:
        if not self._zoom_history:
            return
        self._view_bounds = self._zoom_history.pop()
        self.update()

    def _screen_point(self, x: float, y: float) -> QtCore.QPointF:
        plot = self._plot_rect()
        xmin, xmax, ymin, ymax = self._bounds()
        px = plot.left() + (x - xmin) / (xmax - xmin) * plot.width()
        py = plot.bottom() - (y - ymin) / (ymax - ymin) * plot.height()
        return QtCore.QPointF(px, py)

    def _data_point(self, pos: QtCore.QPointF) -> tuple[float, float]:
        plot = self._plot_rect()
        xmin, xmax, ymin, ymax = self._bounds()
        if plot.width() <= 0 or plot.height() <= 0:
            return xmin, ymin
        x = xmin + (pos.x() - plot.left()) / plot.width() * (xmax - xmin)
        y = ymin + (plot.bottom() - pos.y()) / plot.height() * (ymax - ymin)
        return float(x), float(y)

    def _nearest_point_index(self, pos: QtCore.QPointF, max_dist: float = 16.0) -> int:
        best_index = -1
        best_dist2 = max_dist * max_dist
        for i, (x, y) in enumerate(self.points):
            pt = self._screen_point(x, y)
            dx = pt.x() - pos.x()
            dy = pt.y() - pos.y()
            d2 = dx * dx + dy * dy
            if d2 < best_dist2:
                best_dist2 = d2
                best_index = i
        return best_index

    def select_index(self, index: int, emit_signal: bool = False) -> None:
        if not (0 <= index < len(self.points)):
            return
        self.selected_index = index
        self.update()
        if emit_signal:
            self.pointActivated.emit(self.payloads[index])

    def set_selected_payload(self, payload: object) -> None:
        for index, candidate in enumerate(self.payloads):
            if candidate is payload:
                self.select_index(index, emit_signal=False)
                return
        if self.selected_index != -1:
            self.selected_index = -1
            self.update()

    def _vertical_zoom_from_bottom(self, factor: float) -> None:
        if not self.points:
            return
        xmin, xmax, ymin, ymax = self._bounds()
        current_height = ymax - ymin
        new_height = current_height * factor
        if new_height <= 1.0e-14:
            return
        self._set_bounds((xmin, xmax, ymin, ymin + new_height), push_history=True)

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:
        if not self.points:
            event.ignore()
            return
        delta = event.angleDelta().y()
        if delta == 0:
            event.ignore()
            return
        # Mouse-wheel zoom is vertical only.  The lower edge is fixed and only
        # the upper edge moves.
        factor = 0.85 if delta > 0 else 1.0 / 0.85
        self._vertical_zoom_from_bottom(factor)
        event.accept()

    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.undo_zoom()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        if not self.points:
            super().mousePressEvent(event)
            return
        if event.button() in (QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.MiddleButton):
            self._drag_button = event.button()
            self._drag_start_pos = event.position()
            self._drag_current_pos = event.position()
            self._drag_start_bounds = self._bounds()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._drag_button is None or self._drag_start_pos is None:
            super().mouseMoveEvent(event)
            return
        self._drag_current_pos = event.position()

        if self._drag_button == QtCore.Qt.MouseButton.MiddleButton and self._drag_start_bounds is not None:
            plot = self._plot_rect()
            if plot.width() > 0 and plot.height() > 0:
                xmin, xmax, ymin, ymax = self._drag_start_bounds
                # Middle-button drag pans only vertically.  Keep the x-axis
                # range fixed so the step axis remains stable while inspecting
                # energy changes.
                dy_pixels = event.position().y() - self._drag_start_pos.y()
                dy = dy_pixels / plot.height() * (ymax - ymin)
                self._set_bounds((xmin, xmax, ymin + dy, ymax + dy), push_history=False)
        else:
            self.update()
        event.accept()

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._drag_button is None or self._drag_start_pos is None:
            super().mouseReleaseEvent(event)
            return

        button = self._drag_button
        start = self._drag_start_pos
        end = event.position()
        moved = (end - start).manhattanLength()
        start_bounds = self._drag_start_bounds

        self._drag_button = None
        self._drag_start_pos = None
        self._drag_current_pos = None
        self._drag_start_bounds = None

        if button == QtCore.Qt.MouseButton.LeftButton:
            if moved >= 8:
                plot = self._plot_rect()
                r = QtCore.QRectF(start, end).normalized()
                r = r.intersected(QtCore.QRectF(plot))
                if r.width() > 6 and r.height() > 6:
                    x1, y1 = self._data_point(r.topLeft())
                    x2, y2 = self._data_point(r.bottomRight())
                    self._set_bounds((min(x1, x2), max(x1, x2), min(y1, y2), max(y1, y2)), push_history=True)
            elif self.point_selection_enabled:
                index = self._nearest_point_index(end)
                if index >= 0:
                    self.select_index(index, emit_signal=True)
                else:
                    self.update()
            else:
                self.update()
        elif button == QtCore.Qt.MouseButton.MiddleButton:
            if moved >= 3 and start_bounds is not None:
                if not self._zoom_history or self._zoom_history[-1] != start_bounds:
                    self._zoom_history.append(start_bounds)
                    if len(self._zoom_history) > 200:
                        self._zoom_history = self._zoom_history[-200:]
            self.update()
        else:
            self.update()

        event.accept()

    def contextMenuEvent(self, event: QtGui.QContextMenuEvent) -> None:
        menu = QtWidgets.QMenu(self)

        save_action = menu.addAction("Save image...")
        reset_action = menu.addAction("Reset zoom")
        grid_action = menu.addAction("Show grid")
        grid_action.setCheckable(True)
        grid_action.setChecked(self.show_grid)

        action = menu.exec(event.globalPos())
        if action is save_action:
            self.save_image()
        elif action is reset_action:
            self.reset_zoom()
        elif action is grid_action:
            self.show_grid = grid_action.isChecked()
            self.update()

    def save_image(self) -> None:
        path, _selected = get_save_file_name(
            self,
            title="Save plot image",
            suggested_name="energy_plot.png",
            file_filter="PNG image (*.png);;JPEG image (*.jpg *.jpeg);;Bitmap image (*.bmp)",
        )
        if not path:
            return
        image = QtGui.QImage(max(1, self.width()), max(1, self.height()), QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QtGui.QColor("white"))
        painter = QtGui.QPainter(image)
        self.render(painter)
        painter.end()
        image.save(path)

    def _nice_tick_step(self, span: float, target_count: int = 5) -> float:
        if not math.isfinite(span) or span <= 0.0:
            return 1.0
        raw = span / max(1, target_count)
        exponent = math.floor(math.log10(raw))
        fraction = raw / (10.0 ** exponent)
        if fraction <= 1.0:
            nice = 1.0
        elif fraction <= 2.0:
            nice = 2.0
        elif fraction <= 5.0:
            nice = 5.0
        else:
            nice = 10.0
        return nice * (10.0 ** exponent)

    def _nice_ticks(self, vmin: float, vmax: float, target_count: int = 5) -> List[float]:
        if not math.isfinite(vmin) or not math.isfinite(vmax) or vmax <= vmin:
            return []
        step = self._nice_tick_step(vmax - vmin, target_count)
        if step <= 0.0:
            return []
        first = math.ceil(vmin / step) * step
        ticks: List[float] = []
        value = first
        # Add a small tolerance to catch values very close to vmax.
        limit = vmax + step * 1.0e-9
        while value <= limit and len(ticks) < 100:
            if vmin < value < vmax:
                ticks.append(float(value))
            value += step
        return ticks

    def _nice_integer_tick_step(self, span: float, target_count: int = 6) -> int:
        return max(1, int(math.ceil(self._nice_tick_step(max(1.0, span), target_count))))

    def _integer_ticks(self, vmin: float, vmax: float, target_count: int = 6) -> List[int]:
        if not math.isfinite(vmin) or not math.isfinite(vmax) or vmax <= vmin:
            return []
        step = self._nice_integer_tick_step(vmax - vmin, target_count)
        first = int(math.ceil(vmin / step) * step)
        ticks: List[int] = []
        value = first
        while value <= vmax + 1.0e-9 and len(ticks) < 100:
            if vmin < value < vmax:
                ticks.append(int(value))
            value += step
        return ticks

    def _y_label_ticks(self, ymin: float, ymax: float) -> List[float]:
        ticks = [float(ymin), *self._nice_ticks(ymin, ymax, target_count=6), float(ymax)]
        out: List[float] = []
        for value in ticks:
            if not any(abs(value - old) <= 1.0e-12 * max(1.0, abs(value), abs(old)) for old in out):
                out.append(value)
        return out

    def _x_to_screen(self, x: float, plot: QtCore.QRect, xmin: float, xmax: float) -> float:
        return plot.left() + (x - xmin) / (xmax - xmin) * plot.width()

    def _y_to_screen(self, y: float, plot: QtCore.QRect, ymin: float, ymax: float) -> float:
        return plot.bottom() - (y - ymin) / (ymax - ymin) * plot.height()

    def _draw_grid(self, painter: QtGui.QPainter, plot: QtCore.QRect, xmin: float, xmax: float, ymin: float, ymax: float) -> None:
        if not self.show_grid:
            return
        painter.save()
        painter.setPen(QtGui.QPen(QtGui.QColor(225, 225, 225), 1))

        # Grid lines are placed at axis values.  The x axis represents step
        # numbers, so use integer tick positions.  The y axis uses nice numeric
        # ticks that update with vertical zoom/pan.
        for x_value in self._integer_ticks(xmin, xmax, target_count=6):
            x = self._x_to_screen(float(x_value), plot, xmin, xmax)
            painter.drawLine(QtCore.QPointF(x, plot.top()), QtCore.QPointF(x, plot.bottom()))
        for y_value in self._nice_ticks(ymin, ymax, target_count=6):
            y = self._y_to_screen(y_value, plot, ymin, ymax)
            painter.drawLine(QtCore.QPointF(plot.left(), y), QtCore.QPointF(plot.right(), y))

        painter.restore()

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        del event
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QtGui.QColor("white"))

        plot = self._plot_rect()
        painter.setPen(QtGui.QPen(QtGui.QColor(30, 30, 30), 1))
        painter.drawText(12, 24, self.title)
        painter.drawText(plot.center().x() - 50, self.height() - 16, self.x_label)
        painter.save()
        painter.translate(16, plot.center().y() + 50)
        painter.rotate(-90)
        painter.drawText(0, 0, self.y_label)
        painter.restore()

        if not self.points:
            painter.drawRect(plot)
            painter.drawText(plot, QtCore.Qt.AlignmentFlag.AlignCenter, "No data")
            painter.end()
            return

        xmin, xmax, ymin, ymax = self._bounds()

        # Clip all plot contents to the frame so zoomed/panned geometry never
        # protrudes outside the graph border.
        painter.save()
        painter.setClipRect(plot.adjusted(1, 1, -1, -1))
        self._draw_grid(painter, plot, xmin, xmax, ymin, ymax)

        painter.setPen(QtGui.QPen(QtGui.QColor(0, 80, 170), 2))
        if self.stems:
            y0 = self._screen_point(0.0, 0.0).y() if ymin <= 0.0 <= ymax else plot.bottom()
            for index, (x, y) in enumerate(self.points):
                pt = self._screen_point(x, y)
                painter.setPen(QtGui.QPen(QtGui.QColor(0, 80, 170), 2))
                painter.drawLine(QtCore.QPointF(pt.x(), y0), pt)
                if self.show_points:
                    if index == self.selected_index:
                        painter.setPen(QtGui.QPen(QtGui.QColor(210, 70, 0), 3))
                        painter.setBrush(QtGui.QBrush(QtGui.QColor(255, 210, 120)))
                        painter.drawEllipse(pt, 7.0, 7.0)
                        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
                    else:
                        painter.drawEllipse(pt, 3.0, 3.0)
        else:
            prev = None
            for index, (x, y) in enumerate(self.points):
                pt = self._screen_point(x, y)
                painter.setPen(QtGui.QPen(QtGui.QColor(0, 80, 170), 2))
                if prev is not None:
                    painter.drawLine(prev, pt)
                if self.show_points:
                    if index == self.selected_index:
                        painter.setPen(QtGui.QPen(QtGui.QColor(210, 70, 0), 3))
                        painter.setBrush(QtGui.QBrush(QtGui.QColor(255, 210, 120)))
                        painter.drawEllipse(pt, 7.0, 7.0)
                        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
                    else:
                        painter.drawEllipse(pt, 3.5, 3.5)
                prev = pt

        if (
            self._drag_button == QtCore.Qt.MouseButton.LeftButton
            and self._drag_start_pos is not None
            and self._drag_current_pos is not None
            and (self._drag_current_pos - self._drag_start_pos).manhattanLength() >= 8
        ):
            rect = QtCore.QRectF(self._drag_start_pos, self._drag_current_pos).normalized()
            rect = rect.intersected(QtCore.QRectF(plot))
            painter.setPen(QtGui.QPen(QtGui.QColor(210, 70, 0), 1, QtCore.Qt.PenStyle.DashLine))
            painter.setBrush(QtGui.QColor(210, 70, 0, 35))
            painter.drawRect(rect)
        painter.restore()

        painter.setPen(QtGui.QPen(QtGui.QColor(30, 30, 30), 1))
        painter.drawRect(plot)
        painter.setPen(QtGui.QPen(QtGui.QColor(60, 60, 60), 1))

        font_metrics = painter.fontMetrics()

        # X-axis tick labels are shown at integer grid positions.
        for x_value in self._integer_ticks(xmin, xmax, target_count=6):
            x = self._x_to_screen(float(x_value), plot, xmin, xmax)
            label = f"{int(x_value)}"
            width = font_metrics.horizontalAdvance(label)
            painter.drawText(QtCore.QPointF(x - width / 2.0, plot.bottom() + 18), label)

        # Y-axis tick labels are shown at horizontal grid intersections and at
        # both ends.  Values are always displayed with four decimals.
        for y_value in self._y_label_ticks(ymin, ymax):
            y = self._y_to_screen(y_value, plot, ymin, ymax)
            label = f"{y_value:.4f}"
            width = font_metrics.horizontalAdvance(label)
            painter.drawText(QtCore.QPointF(plot.left() - width - 10, y + font_metrics.ascent() / 2.0 - 2), label)

        painter.end()


class CombinedSpectrumPlotWidget(SimplePlotWidget):
    """Interactive spectrum plot that overlays stick and broadened series.

    Selection is intentionally stick-based.  A broadened curve point is a
    sampled convolution and may map ambiguously to a normal mode, while each
    stick has a stable source payload.
    """

    def __init__(
        self,
        sticks: List[Tuple[float, float]],
        broadened: List[Tuple[float, float]],
        title: str,
        x_label: str,
        y_label: str,
        stick_payloads: Optional[List[object]] = None,
        parent: Optional[QtWidgets.QWidget] = None,
    ) -> None:
        super().__init__(
            sticks,
            title,
            x_label,
            y_label,
            stems=True,
            payloads=stick_payloads,
            x_bounds_override=None,
            show_points=True,
            point_selection_enabled=True,
            parent=parent,
        )
        self.setObjectName("combined_spectrum_plot")
        self.stick_points = self.points
        self.broadened_points = [(float(x), float(y)) for x, y in broadened if x is not None and y is not None]
        self.show_sticks = True
        self.show_broadened = True

    def set_show_sticks(self, visible: bool) -> None:
        if self.show_sticks == bool(visible):
            return
        self.show_sticks = bool(visible)
        self.update()

    def set_show_broadened(self, visible: bool) -> None:
        if self.show_broadened == bool(visible):
            return
        self.show_broadened = bool(visible)
        self.update()

    def set_broadened_points(self, broadened: List[Tuple[float, float]]) -> None:
        self.broadened_points = [(float(x), float(y)) for x, y in broadened if x is not None and y is not None]
        self.update()

    def set_spectrum_data(
        self,
        sticks: List[Tuple[float, float]],
        broadened: List[Tuple[float, float]],
        *,
        x_label: str,
        stick_payloads: Optional[List[object]] = None,
    ) -> None:
        """Replace both displayed spectrum series while preserving selection."""

        selected_payload: object | None = None
        if 0 <= self.selected_index < len(self.payloads):
            selected_payload = self.payloads[self.selected_index]

        self.points = [(float(x), float(y)) for x, y in sticks if x is not None and y is not None]
        self.stick_points = self.points
        self.payloads = list(stick_payloads or range(len(self.points)))
        if len(self.payloads) < len(self.points):
            self.payloads.extend([None] * (len(self.points) - len(self.payloads)))
        self.broadened_points = [(float(x), float(y)) for x, y in broadened if x is not None and y is not None]
        self.x_label = str(x_label)
        self._view_bounds = None
        self._zoom_history.clear()
        self.selected_index = -1
        if selected_payload is not None:
            for index, payload in enumerate(self.payloads):
                if payload == selected_payload:
                    self.selected_index = index
                    break
        self.update()

    def visible_series_count(self) -> int:
        return int(bool(self.show_sticks and self.stick_points)) + int(bool(self.show_broadened and self.broadened_points))

    def _plotted_points(self) -> List[Tuple[float, float]]:
        points: List[Tuple[float, float]] = []
        if self.show_sticks:
            points.extend(self.stick_points)
        if self.show_broadened:
            points.extend(self.broadened_points)
        return points or self.stick_points or self.broadened_points

    def _data_bounds(self) -> tuple[float, float, float, float]:
        points = self._plotted_points()
        if not points:
            return 0.0, 1.0, 0.0, 1.0
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        xmin, xmax = min(xs), max(xs)
        ymin, ymax = min(0.0, min(ys)), max(ys)
        if xmax == xmin:
            xmax = xmin + 1.0
        if ymax == ymin:
            pad = abs(ymax) * 0.1 + 1.0
            ymin -= pad
            ymax += pad
        else:
            pad = (ymax - ymin) * 0.08
            ymin -= pad
            ymax += pad
        return xmin, xmax, ymin, ymax

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        del event
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QtGui.QColor("white"))

        plot = self._plot_rect()
        painter.setPen(QtGui.QPen(QtGui.QColor(30, 30, 30), 1))
        painter.drawText(12, 24, self.title)
        painter.drawText(plot.center().x() - 50, self.height() - 16, self.x_label)
        painter.save()
        painter.translate(16, plot.center().y() + 50)
        painter.rotate(-90)
        painter.drawText(0, 0, self.y_label)
        painter.restore()

        if not self._plotted_points():
            painter.drawRect(plot)
            painter.drawText(plot, QtCore.Qt.AlignmentFlag.AlignCenter, "No data")
            painter.end()
            return

        xmin, xmax, ymin, ymax = self._bounds()
        painter.save()
        painter.setClipRect(plot.adjusted(1, 1, -1, -1))
        self._draw_grid(painter, plot, xmin, xmax, ymin, ymax)

        if self.show_broadened and self.broadened_points:
            painter.setPen(QtGui.QPen(QtGui.QColor(0, 80, 170), 2))
            prev = None
            for x, y in self.broadened_points:
                pt = self._screen_point(x, y)
                if prev is not None:
                    painter.drawLine(prev, pt)
                prev = pt

        if self.show_sticks and self.stick_points:
            y0 = self._screen_point(0.0, 0.0).y() if ymin <= 0.0 <= ymax else plot.bottom()
            for index, (x, y) in enumerate(self.stick_points):
                pt = self._screen_point(x, y)
                painter.setPen(QtGui.QPen(QtGui.QColor(70, 70, 70), 2))
                painter.drawLine(QtCore.QPointF(pt.x(), y0), pt)
                if self.show_points:
                    if index == self.selected_index:
                        painter.setPen(QtGui.QPen(QtGui.QColor(210, 70, 0), 3))
                        painter.setBrush(QtGui.QBrush(QtGui.QColor(255, 210, 120)))
                        painter.drawEllipse(pt, 7.0, 7.0)
                        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
                    else:
                        painter.drawEllipse(pt, 3.0, 3.0)

        if (
            self._drag_button == QtCore.Qt.MouseButton.LeftButton
            and self._drag_start_pos is not None
            and self._drag_current_pos is not None
            and (self._drag_current_pos - self._drag_start_pos).manhattanLength() >= 8
        ):
            rect = QtCore.QRectF(self._drag_start_pos, self._drag_current_pos).normalized()
            rect = rect.intersected(QtCore.QRectF(plot))
            painter.setPen(QtGui.QPen(QtGui.QColor(210, 70, 0), 1, QtCore.Qt.PenStyle.DashLine))
            painter.setBrush(QtGui.QColor(210, 70, 0, 35))
            painter.drawRect(rect)
        painter.restore()

        painter.setPen(QtGui.QPen(QtGui.QColor(30, 30, 30), 1))
        painter.drawRect(plot)
        painter.setPen(QtGui.QPen(QtGui.QColor(60, 60, 60), 1))
        font_metrics = painter.fontMetrics()
        for x_value in self._integer_ticks(xmin, xmax, target_count=6):
            x = self._x_to_screen(float(x_value), plot, xmin, xmax)
            label = f"{int(x_value)}"
            width = font_metrics.horizontalAdvance(label)
            painter.drawText(QtCore.QPointF(x - width / 2.0, plot.bottom() + 18), label)
        for y_value in self._y_label_ticks(ymin, ymax):
            y = self._y_to_screen(y_value, plot, ymin, ymax)
            label = f"{y_value:.4f}"
            width = font_metrics.horizontalAdvance(label)
            painter.drawText(QtCore.QPointF(plot.left() - width - 10, y + font_metrics.ascent() / 2.0 - 2), label)
        painter.end()

class PlotDialog(QtWidgets.QDialog):
    animationStartRequested = QtCore.Signal()
    animationStopRequested = QtCore.Signal()
    animationSettingsChanged = QtCore.Signal(str, bool, int)

    def __init__(
        self,
        points: List[Tuple[float, float]],
        title: str,
        x_label: str,
        y_label: str,
        stems: bool = False,
        payloads: Optional[List[object]] = None,
        point_callback=None,  # noqa: ANN001
        enable_animation_controls: bool = False,
        x_bounds_override: Optional[tuple[float, float]] = None,
        show_points: bool = True,
        point_selection_enabled: bool = True,
        parent: Optional[QtWidgets.QWidget] = None,
    ) -> None:
        super().__init__(parent)
        from molecule_editor.gui.app_icon import apply_app_icon

        apply_app_icon(self)
        self.setWindowTitle(title)
        self.setWindowModality(QtCore.Qt.WindowModality.NonModal)
        self._point_callback = point_callback
        self._enable_animation_controls = bool(enable_animation_controls)
        self._updating_animation_controls = False

        layout = QtWidgets.QVBoxLayout(self)
        self.plot = SimplePlotWidget(
            points,
            title,
            x_label,
            y_label,
            stems,
            payloads,
            x_bounds_override,
            show_points=show_points,
            point_selection_enabled=point_selection_enabled,
            parent=self,
        )
        if point_callback is not None:
            self.plot.pointActivated.connect(point_callback)
        layout.addWidget(self.plot)

        controls = QtWidgets.QHBoxLayout()
        self.animation_button: Optional[QtWidgets.QPushButton] = None
        self.playback_combo: Optional[QtWidgets.QComboBox] = None
        self.reverse_box: Optional[QtWidgets.QCheckBox] = None
        self.speed_spin: Optional[QtWidgets.QSpinBox] = None
        self.speed_slider: Optional[QtWidgets.QSlider] = None

        if enable_animation_controls:
            self.animation_button = QtWidgets.QPushButton("アニメーション開始")
            self.animation_button.clicked.connect(self.toggle_animation)

            self.playback_combo = QtWidgets.QComboBox()
            self.playback_combo.addItem("1回", "once")
            self.playback_combo.addItem("ループ", "loop")
            self.playback_combo.addItem("往復", "pingpong")
            self.playback_combo.setCurrentIndex(1)
            self.playback_combo.currentIndexChanged.connect(self._emit_animation_settings)

            self.reverse_box = QtWidgets.QCheckBox("逆再生")
            self.reverse_box.toggled.connect(self._emit_animation_settings)

            speed_control = NumericSpinSlider(
                minimum=1,
                maximum=100,
                value=40,
                step=1,
                integer=True,
                disable_mouse_wheel=False,
                parent=self,
            )
            self.speed_spin = speed_control.spinbox
            self.speed_slider = speed_control.slider
            speed_control.valueChanged.connect(lambda _value: self._emit_animation_settings())

            controls.addWidget(self.animation_button)
            controls.addWidget(QtWidgets.QLabel("モード"))
            controls.addWidget(self.playback_combo)
            controls.addWidget(self.reverse_box)
            controls.addWidget(QtWidgets.QLabel("速度"))
            controls.addWidget(speed_control, 1)
        else:
            controls.addStretch(1)

        close_button = QtWidgets.QPushButton("閉じる")
        close_button.clicked.connect(self.accept)
        controls.addWidget(close_button)

        layout.addLayout(controls)
        self.resize(760, 520)

    def animation_settings(self) -> tuple[str, bool, int]:
        mode = "loop"
        reverse = False
        speed = 40
        if self.playback_combo is not None:
            mode = str(self.playback_combo.currentData() or "loop")
        if self.reverse_box is not None:
            reverse = bool(self.reverse_box.isChecked())
        if self.speed_spin is not None:
            speed = int(self.speed_spin.value())
        return mode, reverse, speed

    def _emit_animation_settings(self) -> None:
        if self._updating_animation_controls or not self._enable_animation_controls:
            return
        mode, reverse, speed = self.animation_settings()
        self.animationSettingsChanged.emit(mode, reverse, speed)

    def start_animation(self) -> None:
        if not self.plot.points or not self._enable_animation_controls:
            return
        if self.plot.selected_index < 0:
            self.plot.select_index(0, emit_signal=True)
        self._emit_animation_settings()
        self.animationStartRequested.emit()

    def stop_animation(self) -> None:
        if not self._enable_animation_controls:
            return
        self.animationStopRequested.emit()

    def toggle_animation(self) -> None:
        if not self._enable_animation_controls:
            return
        if self.animation_button is not None and self.animation_button.property("running"):
            self.stop_animation()
        else:
            self.start_animation()

    def set_animation_running(self, running: bool) -> None:
        if self.animation_button is not None:
            self.animation_button.setProperty("running", bool(running))
            self.animation_button.setText("アニメーション停止" if running else "アニメーション開始")

    def set_animation_settings(self, mode: str, reverse: bool, speed: int) -> None:
        self._updating_animation_controls = True
        try:
            if self.playback_combo is not None:
                index = self.playback_combo.findData(mode)
                if index >= 0:
                    self.playback_combo.setCurrentIndex(index)
            if self.reverse_box is not None:
                self.reverse_box.setChecked(bool(reverse))
            if self.speed_spin is not None:
                self.speed_spin.setValue(int(speed))
        finally:
            self._updating_animation_controls = False

    def set_selected_payload(self, payload: object) -> None:
        self.plot.set_selected_payload(payload)

    def done(self, result: int) -> None:
        if self._enable_animation_controls:
            self.animationStopRequested.emit()
        super().done(result)

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        if self._enable_animation_controls:
            self.animationStopRequested.emit()
        super().closeEvent(event)
