"""Publication layout for existing VTK crystal figure views."""

from dataclasses import replace
from pathlib import Path

from PySide6 import QtCore, QtGui

from molecule_editor.crystal.comparison_figure import (
    COMPARISON_SUFFIX, comparison_caption, comparison_snapshot,
)
from molecule_editor.crystal.external_field_display import shared_field_legends
from molecule_editor.crystal.scene_storage import _write_scene_bytes, restore_crystal_scene_file
from molecule_editor.gui.crystal_figure_png import capture_crystal_figure_png, wrap_legend


def comparison_legend(views, panels):
    entries = []
    for view, panel in zip(views, panels, strict=True):
        for row in getattr(view, "_crystal_legend_labels", ()):
            if row.actor.GetVisibility():
                text = str(row.mapper.GetInput())
                if not text.startswith("--"):
                    text = f"{panel.title} · {text}"
                item = (text, tuple(row.mapper.GetTextProperty().GetColor()))
                if item not in entries:
                    entries.append(item)
        entries.extend((f"{panel.title} · {text}", color)
                       for text, color in getattr(view, "_crystal_analysis_legends", ()))
    return entries


def render_comparison_image(comparison, views, *, legend=None):
    settings = comparison.export.clipped()
    legend = comparison_legend(views, comparison.panels) if legend is None else legend
    width, height = settings.pixel_dimensions()
    gap = round(settings.margin_mm * settings.dpi / 25.4)
    font = QtGui.QFont("Arial")
    font.setPixelSize(max(1, round(settings.font_size_pt * settings.dpi / 72)))
    legend = wrap_legend(legend, font, width - 2 * gap)
    metrics = QtGui.QFontMetrics(font)
    line = metrics.height() + 4
    field_legends = shared_field_legends((view.molecule for view in views),
                                        (panel.title for panel in comparison.panels), comparison.field_ranges)
    field_legend_height = 3 * line * len(field_legends)
    columns = 2
    rows = (len(views) + columns - 1) // columns
    tile_w = (width - (columns + 1) * gap) // columns
    tile_h = (height - (rows + 1) * gap - line * (rows + len(legend)) - field_legend_height) // rows
    if min(tile_w, tile_h) < 10:
        raise ValueError("余白と凡例を含めた比較図に十分な描画領域がありません。")
    tile = replace(settings, width_mm=tile_w * 25.4 / settings.dpi, height_mm=tile_h * 25.4 / settings.dpi, margin_mm=0)
    image = QtGui.QImage(width, height, QtGui.QImage.Format_RGBA8888)
    if image.isNull():
        raise RuntimeError("比較図の画像を確保できませんでした。")
    image.fill(QtCore.Qt.transparent if settings.transparent_background else QtCore.Qt.white)
    painter = QtGui.QPainter(image)
    try:
        painter.setFont(font)
        painter.setRenderHint(QtGui.QPainter.TextAntialiasing)
        for index, (panel, view) in enumerate(zip(comparison.panels, views, strict=True)):
            row, col = divmod(index, columns)
            x = gap + col * (tile_w + gap)
            y = gap + row * (tile_h + gap + line)
            painter.setPen(QtGui.QColor("black"))
            painter.drawText(x, y + metrics.ascent(), metrics.elidedText(panel.title, QtCore.Qt.ElideRight, tile_w))
            capture = capture_crystal_figure_png(view, tile, angstrom_per_mm=comparison.angstrom_per_mm,
                                                 include_contact_legend=False, include_shared_field_legend=False)
            painter.drawImage(x, y + line, capture)
        if field_legends:
            from molecule_editor.gui.crystal_external_field_view import draw_field_legend

            top = height - gap - line * len(legend) - field_legend_height
            for row, field_legend in enumerate(field_legends):
                draw_field_legend(painter, field_legend, gap, top + 3 * line * row, width - 2 * gap, line)
        for index, (text, color) in enumerate(legend):
            painter.setPen(QtGui.QColor.fromRgbF(*color))
            y = height - gap - line * (len(legend) - index) + metrics.ascent()
            painter.drawText(gap, y, metrics.elidedText(text, QtCore.Qt.ElideRight, width - 2 * gap))
    finally:
        painter.end()
    image.setDotsPerMeterX(round(settings.dpi / 0.0254))
    image.setDotsPerMeterY(round(settings.dpi / 0.0254))
    return image


def export_comparison_image(path, comparison, views):
    target = Path(path).with_suffix(".png")
    for view in views:
        view.settle_crystal_figure_rendering()
    legend = comparison_legend(views, comparison.panels)
    snapshot = comparison_snapshot(comparison)
    caption = comparison_caption(comparison, target, legend=legend)
    image = render_comparison_image(comparison, views, legend=legend)
    image.setText("Description", caption)
    output = QtCore.QSaveFile(str(target))
    if not output.open(QtCore.QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(output.errorString())
    if not image.save(output, "PNG"):
        output.cancelWriting()
        raise OSError(f"比較図を書き出せませんでした。{target}")
    sidecars = ((target.with_suffix(COMPARISON_SUFFIX), snapshot), (target.with_suffix(".txt"), caption.encode("utf-8")))
    updated = []
    try:
        for sidecar, data in sidecars:
            previous = sidecar.read_bytes() if sidecar.exists() else None
            _write_scene_bytes(sidecar, data)
            updated.append((sidecar, previous))
        if not output.commit():
            raise OSError(output.errorString())
    except OSError:
        for sidecar, previous in reversed(updated):
            restore_crystal_scene_file(sidecar, previous)
        raise
    return target
