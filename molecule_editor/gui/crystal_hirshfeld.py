"""Area-weighted fingerprint plots and linked surface selection."""

from __future__ import annotations

from math import log1p

from PySide6 import QtCore, QtGui, QtWidgets


def _analysis(layer):
    return (layer or {}).get("hirshfeld") or {}


def fingerprint_plot_rect(rect):
    """Reserve physical space for axes around a square plot."""
    rect = QtCore.QRectF(rect)
    left = rect.left() + 82
    top = rect.top() + 28
    side = max(1, min(rect.width() - 106, rect.height() - 87))
    return QtCore.QRectF(left, top, side, side)


def fingerprint_bin_rect(rect, fingerprint, di_index, de_index):
    plot = fingerprint_plot_rect(rect)
    di, de = fingerprint["di_edges"], fingerprint["de_edges"]
    x = plot.left() + plot.width() * (di[di_index] - di[0]) / (di[-1] - di[0])
    right = plot.left() + plot.width() * (di[di_index + 1] - di[0]) / (di[-1] - di[0])
    top = plot.bottom() - plot.height() * (de[de_index + 1] - de[0]) / (de[-1] - de[0])
    bottom = plot.bottom() - plot.height() * (de[de_index] - de[0]) / (de[-1] - de[0])
    return QtCore.QRectF(x, top, right - x, bottom - top)


def _selected_bins(analysis):
    selection = analysis.get("selection") or {}
    bins = {tuple(item) for item in selection.get("bins") or ()}
    properties = analysis.get("triangle_properties") or {}
    for index in selection.get("triangles") or ():
        if 0 <= index < len(properties.get("bin_indices") or ()):
            indices = properties["bin_indices"][index]
            if indices is not None and all(value is not None and value >= 0 for value in indices):
                bins.add(tuple(indices))
    return bins


def draw_fingerprint(painter, rect, layer):
    """Draw the saved fingerprint using the supplied painter and rectangle."""
    analysis = _analysis(layer)
    fingerprint = analysis.get("fingerprint") or {}
    rect = QtCore.QRectF(rect)
    painter.save()
    try:
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setPen(QtGui.QColor("black"))
        if not fingerprint:
            painter.drawText(rect, QtCore.Qt.AlignCenter, "fingerprintの計算結果がありません。")
            return
        plot = fingerprint_plot_rect(rect)
        di, de = fingerprint["di_edges"], fingerprint["de_edges"]
        values = fingerprint["area"]
        max_area = max((value for row in values for value in row), default=0)
        selection = analysis.get("selection") or {}
        selected_bins = _selected_bins(analysis)
        active = bool(selected_bins or selection.get("pair"))
        for i, row in enumerate(values):
            for e, value in enumerate(row):
                if value <= 0:
                    continue
                strength = log1p(value / max_area * 99) / log1p(99) if max_area else 0
                color = QtGui.QColor.fromHsvF(.62 - .62 * strength, .83, .98)
                if active and (i, e) not in selected_bins:
                    color = QtGui.QColor(210, 210, 210)
                painter.fillRect(fingerprint_bin_rect(rect, fingerprint, i, e), color)
        painter.setPen(QtGui.QPen(QtGui.QColor("#b11b1b"), 2))
        for i, e in selected_bins:
            if 0 <= i < len(di) - 1 and 0 <= e < len(de) - 1:
                painter.drawRect(fingerprint_bin_rect(rect, fingerprint, i, e))
        painter.setPen(QtGui.QColor("black"))
        painter.drawRect(plot)
        metrics = painter.fontMetrics()
        for index in range(5):
            fraction = index / 4
            x, y = plot.left() + fraction * plot.width(), plot.bottom() - fraction * plot.height()
            di_text = f"{di[0] + fraction * (di[-1] - di[0]):.3g}"
            de_text = f"{de[0] + fraction * (de[-1] - de[0]):.3g}"
            painter.drawLine(QtCore.QPointF(x, plot.bottom()), QtCore.QPointF(x, plot.bottom() + 4))
            painter.drawText(QtCore.QPointF(x - metrics.horizontalAdvance(di_text) / 2, plot.bottom() + metrics.height() + 3), di_text)
            painter.drawLine(QtCore.QPointF(plot.left() - 4, y), QtCore.QPointF(plot.left(), y))
            painter.drawText(QtCore.QPointF(plot.left() - metrics.horizontalAdvance(de_text) - 8, y + metrics.ascent() / 2), de_text)
        painter.drawText(QtCore.QRectF(plot.left(), plot.bottom() + metrics.height() + 8, plot.width(), metrics.height() * 1.3),
                         QtCore.Qt.AlignCenter, "d_i / Å")
        painter.save()
        painter.translate(rect.left() + 14, plot.center().y())
        painter.rotate(-90)
        painter.drawText(QtCore.QRectF(-plot.height() / 2, -metrics.height(), plot.height(), metrics.height() * 1.4),
                         QtCore.Qt.AlignCenter, "d_e / Å")
        painter.restore()
        painter.drawText(QtCore.QRectF(plot.left(), rect.top(), plot.width(), metrics.height() * 1.3),
                         QtCore.Qt.AlignLeft, "面積重み付き fingerprint")
    finally:
        painter.restore()


class FingerprintWidget(QtWidgets.QWidget):
    selectionChanged = QtCore.Signal(object)

    def __init__(self, layer, parent=None):
        super().__init__(parent)
        self.layer = layer
        self.setMinimumSize(340, 350)
        self.setObjectName("hirshfeld_fingerprint")
        self.setAccessibleName("面積重み付きfingerprint、横軸 d_i、縦軸 d_e")

    def sizeHint(self):
        return QtCore.QSize(480, 490)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), self.palette().base())
        draw_fingerprint(painter, self.rect(), self.layer)

    def bin_rect(self, di_index, de_index):
        return fingerprint_bin_rect(self.rect(), _analysis(self.layer)["fingerprint"], di_index, de_index)

    def mousePressEvent(self, event):
        if event.button() != QtCore.Qt.LeftButton:
            return super().mousePressEvent(event)
        analysis = _analysis(self.layer)
        fingerprint = analysis.get("fingerprint") or {}
        if not fingerprint or not fingerprint_plot_rect(self.rect()).contains(event.position()):
            return
        di, de = fingerprint["di_edges"], fingerprint["de_edges"]
        for i in range(len(di) - 1):
            for e in range(len(de) - 1):
                if self.bin_rect(i, e).contains(event.position()):
                    triangles = [index for index, pair in enumerate(analysis["triangle_properties"]["bin_indices"])
                                 if pair == [i, e]]
                    self.selectionChanged.emit({"triangles": triangles, "bins": [[i, e]], "pair": None})
                    event.accept()
                    return


def current_hirshfeld_layer(window, layer_id):
    molecule = window.view.molecule
    layers = getattr(molecule, "metadata", {}).get("crystal_external_fields") or ()
    return next((layer for layer in layers if layer.get("id") == layer_id and layer.get("hirshfeld")), None)


def set_hirshfeld_selection(window, layer_id, selection):
    layer = current_hirshfeld_layer(window, layer_id)
    if layer is None:
        return
    layer["hirshfeld"]["selection"] = selection
    layer["revision"] = int(layer.get("revision", 0)) + 1
    window.view.molecule.modified = True
    callback = getattr(window.view, "_crystal_hirshfeld_selection_changed", None)
    if callback is not None:
        callback(layer_id, selection)
    refresh_hirshfeld_dialog(window)


def select_hirshfeld_triangle(window, layer_id, triangle_id):
    layer = current_hirshfeld_layer(window, layer_id)
    if layer is None or layer["hirshfeld"].get("status") != "verified":
        return
    properties = layer["hirshfeld"]["triangle_properties"]
    if not 0 <= triangle_id < len(properties["bin_indices"]):
        return
    indices = properties["bin_indices"][triangle_id]
    bins = [indices] if indices is not None and all(value is not None and value >= 0 for value in indices) else []
    set_hirshfeld_selection(window, layer_id, {"triangles": [triangle_id], "bins": bins, "pair": None})


class HirshfeldDialog(QtWidgets.QDialog):
    def __init__(self, window, layer_id):
        super().__init__(window)
        self.layer_id = layer_id
        self._bound_molecule = window.view.molecule
        self.setWindowTitle("Hirshfeld表面とfingerprint")
        self.resize(730, 720)
        layer = current_hirshfeld_layer(window, layer_id)
        layout = QtWidgets.QVBoxLayout(self)
        self.summary = QtWidgets.QLabel(self)
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.plot = FingerprintWidget(layer, self)
        self.plot.selectionChanged.connect(self._select)
        layout.addWidget(self.plot, 1)
        self.pairs = QtWidgets.QTableWidget(self)
        self.pairs.setObjectName("hirshfeld_pairs")
        self.pairs.setColumnCount(4)
        self.pairs.setHorizontalHeaderLabels(["内側", "外側", "面積 / Å²", "全表面積に対する割合 / %"])
        self.pairs.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.pairs.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.pairs.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.pairs.setMaximumHeight(170)
        self.pairs.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.pairs.cellClicked.connect(self._pair_selected)
        layout.addWidget(self.pairs)
        controls = QtWidgets.QHBoxLayout()
        self.pick_surface = QtWidgets.QCheckBox("表面上の位置を選択", self)
        self.pick_surface.setObjectName("hirshfeld_pick_surface")
        self.pick_surface.toggled.connect(self._set_pick)
        controls.addWidget(self.pick_surface)
        self.clear_selection = QtWidgets.QPushButton("選択を解除", self)
        self.clear_selection.setObjectName("hirshfeld_clear_selection")
        self.clear_selection.clicked.connect(self._clear_selection)
        controls.addWidget(self.clear_selection)
        close = QtWidgets.QPushButton("閉じる", self)
        close.clicked.connect(self.close)
        controls.addWidget(close)
        layout.addLayout(controls)
        view_signal = getattr(window.view, "selection_changed", None)
        if view_signal is not None:
            view_signal.connect(self.refresh)
        self.refresh()

    def _select(self, selection):
        set_hirshfeld_selection(self.parentWidget(), self.layer_id, selection)

    def _clear_selection(self):
        self._select({"triangles": [], "bins": [], "pair": None})

    def _set_pick(self, enabled):
        window = self.parentWidget()
        layer = current_hirshfeld_layer(window, self.layer_id)
        available = (layer is not None and layer["hirshfeld"].get("status") == "verified"
                     and layer.get("display", {}).get("visible", True))
        enabled = enabled and available
        view = window.view
        ensure_view = getattr(view, "ensure_view", None)
        if ensure_view is not None:
            view = ensure_view()
        view._crystal_hirshfeld_pick_callback = self._surface_picked if enabled else None
        view._crystal_hirshfeld_pick_layer_id = self.layer_id if enabled else None

    def _surface_picked(self, layer_id, triangle_id):
        if self.isVisible() and self.pick_surface.isChecked() and layer_id == self.layer_id:
            select_hirshfeld_triangle(self.parentWidget(), layer_id, triangle_id)

    def _pair_selected(self, row, column):
        layer = current_hirshfeld_layer(self.parentWidget(), self.layer_id)
        if layer is None or layer["hirshfeld"].get("status") != "verified":
            return
        analysis = layer["hirshfeld"]
        pair = analysis["fingerprint"]["pairs"][row]
        chosen = [pair["inside"], pair["outside"]]
        properties = analysis["triangle_properties"]
        triangles = [index for index, candidate in enumerate(properties["pairs"]) if candidate == chosen]
        bins = sorted({tuple(properties["bin_indices"][index]) for index in triangles
                       if properties["bin_indices"][index] is not None
                       and all(value is not None and value >= 0 for value in properties["bin_indices"][index])})
        self._select({"triangles": triangles, "bins": [list(pair) for pair in bins], "pair": chosen})

    def refresh(self):
        window = self.parentWidget()
        if window.view.molecule is not self._bound_molecule:
            self.pick_surface.setChecked(False)
            self._set_pick(False)
            self._bound_molecule = window.view.molecule
        layer = current_hirshfeld_layer(window, self.layer_id)
        analysis = _analysis(layer)
        fingerprint = analysis.get("fingerprint")
        verified = analysis.get("status") == "verified" and bool(fingerprint)
        can_pick = verified and layer.get("display", {}).get("visible", True)
        self.pick_surface.setEnabled(can_pick)
        self.clear_selection.setEnabled(verified)
        if not can_pick:
            self.pick_surface.setChecked(False)
            self._set_pick(False)
        self.plot.layer = layer
        self.plot.setEnabled(verified)
        self.plot.update()
        if layer is None:
            self.summary.setText("表示中の結晶に対応する解析結果がありません。")
            self.pairs.setRowCount(0)
            return
        diagnostics = " / ".join(str(item.get("message", item)) if isinstance(item, dict) else str(item)
                                 for item in analysis.get("diagnostics") or ())
        if not verified:
            self.summary.setText(f"{layer['name']} · 定義・出典の確認が必要"
                                 + (f"\n{diagnostics}" if diagnostics else ""))
            self.pairs.setRowCount(0)
            return
        total = fingerprint["total_area"]
        missing = fingerprint.get("unclassified_area", 0)
        outside = fingerprint.get("outside_bins_area", 0)
        normalized_missing = fingerprint.get("d_norm_unavailable_area", 0)
        manifest = analysis.get("manifest") or {}
        origin = " / ".join(str(manifest[key]) for key in ("software", "software_version", "resolution") if key in manifest)
        selected = analysis.get("selection") or {}
        area = sum(analysis["triangle_properties"]["areas"][index] for index in selected.get("triangles") or ())
        percentage = area / total * 100 if total else 0
        state = "定義確認済み" if analysis.get("status") == "verified" else "定義・出典の確認が必要"
        self.summary.setText(f"{layer['name']} · {state}" + (f" · {origin}" if origin else "") + "\n"
                             f"全表面積 {total:.6g} Å²、未分類 {missing:.6g} Å²、ビン領域外 {outside:.6g} Å²、"
                             f"d_norm 欠損 {normalized_missing:.6g} Å²\n"
                             f"選択面積 {area:.6g} Å²（全表面積の {percentage:.6g}%）"
                             + (f"\n{diagnostics}" if diagnostics else ""))
        pairs = fingerprint["pairs"]
        self.pairs.setRowCount(len(pairs))
        for row, pair in enumerate(pairs):
            for column, value in enumerate((pair["inside"], pair["outside"], f"{pair['area']:.6g}", f"{pair['percent']:.6g}")):
                self.pairs.setItem(row, column, QtWidgets.QTableWidgetItem(str(value)))
        selection_pair = selected.get("pair")
        if selection_pair:
            row = next((index for index, pair in enumerate(pairs)
                        if [pair["inside"], pair["outside"]] == selection_pair), -1)
            if row >= 0:
                self.pairs.selectRow(row)
        else:
            self.pairs.clearSelection()

    def closeEvent(self, event):
        self.pick_surface.setChecked(False)
        self._set_pick(False)
        return super().closeEvent(event)


def refresh_hirshfeld_dialog(window):
    dialog = getattr(window, "_crystal_hirshfeld_dialog", None)
    if dialog is not None:
        dialog.refresh()


def show_hirshfeld_dialog(window, layer_id=None):
    layers = getattr(window.view.molecule, "metadata", {}).get("crystal_external_fields") or ()
    available = [layer for layer in layers if layer.get("hirshfeld")]
    if not available:
        window.statusBar().showMessage("Hirshfeld表面の解析結果を選択してください。", 6000)
        return None
    if layer_id is None and len(available) > 1:
        names = [f"{index + 1}  {layer['name']}" for index, layer in enumerate(available)]
        name, accepted = QtWidgets.QInputDialog.getItem(window, "Hirshfeld表面とfingerprint", "表示するレイヤー", names, editable=False)
        if not accepted:
            return None
        layer_id = available[names.index(name)]["id"]
    if layer_id is None:
        layer_id = available[0]["id"]
    layer = next((layer for layer in available if layer["id"] == layer_id), None)
    if layer is None:
        window.statusBar().showMessage("指定したHirshfeld表面が表示中の結晶にありません。", 6000)
        return None
    dialog = getattr(window, "_crystal_hirshfeld_dialog", None)
    if dialog is None:
        dialog = HirshfeldDialog(window, layer["id"])
        window._crystal_hirshfeld_dialog = dialog
    elif dialog.layer_id != layer["id"]:
        dialog.close()
        dialog.layer_id = layer["id"]
    dialog.refresh()
    dialog.show()
    dialog.raise_()
    return dialog
