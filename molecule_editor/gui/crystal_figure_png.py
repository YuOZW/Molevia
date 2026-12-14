from __future__ import annotations

"""Fixed-size publication images captured from the current molecular scene."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from vtkmodules.vtkRenderingCore import vtkLight, vtkRenderWindow, vtkWindowToImageFilter

from molecule_editor.crystal.publication_export import CrystalFigureExportSettings
from molecule_editor.crystal.external_field_display import crystal_fields, verified_hirshfeld
from molecule_editor.rendering.layers import SceneLayer
from molecule_editor.rendering.outlines import copy_outline_material
from molecule_editor.rendering.quality import get_rendering_quality_preset
from molecule_editor.utils.lazy_vtk import vtk


def _freeze_prop(prop, *, outline_width: float | None = None):
    frozen = prop.NewInstance()
    frozen.ShallowCopy(prop)
    copy_outline_material(prop, frozen, outline_width)
    if hasattr(prop, "GetProperty") and hasattr(frozen, "SetProperty"):
        source_property = prop.GetProperty()
        frozen_property = source_property.NewInstance()
        frozen_property.DeepCopy(source_property)
        frozen.SetProperty(frozen_property)
    mapper = prop.GetMapper() if hasattr(prop, "GetMapper") else None
    if mapper is not None:
        mapper.Update()
        frozen_mapper = mapper.NewInstance()
        frozen_mapper.ShallowCopy(mapper)
        if mapper.IsA("vtkGlyph3DMapper"):
            frozen_mapper.SetScaleMode(mapper.GetScaleMode())
            frozen_mapper.SetScaleFactor(mapper.GetScaleFactor())
            frozen_mapper.SetScaling(mapper.GetScaling())
            frozen_mapper.SetOrient(mapper.GetOrient())
            frozen_mapper.SetOrientationMode(mapper.GetOrientationMode())
            for array_index in range(5):
                frozen_mapper.SetInputArrayToProcess(array_index, mapper.GetInputArrayInformation(array_index))
        for port in range(mapper.GetNumberOfInputPorts()):
            for connection in range(mapper.GetNumberOfInputConnections(port)):
                data = mapper.GetInputDataObject(port, connection)
                if data is not None:
                    copied = data.NewInstance()
                    copied.DeepCopy(data)
                    frozen_mapper.SetInputDataObject(port, copied)
        # Glyph source data are held on a separate mapper input port.
        if hasattr(mapper, "GetSource") and hasattr(frozen_mapper, "SetSourceData"):
            source = mapper.GetSource(0)
            if source is not None:
                copied = source.NewInstance()
                copied.DeepCopy(source)
                frozen_mapper.SetSourceData(0, copied)
        frozen.SetMapper(frozen_mapper)
    frozen.PickableOff()
    return frozen


def _project(renderer, point) -> tuple[float, float]:
    renderer.SetWorldPoint(float(point[0]), float(point[1]), float(point[2]), 1.0)
    renderer.WorldToDisplay()
    x, y, _ = renderer.GetDisplayPoint()
    return float(x), float(y)


@dataclass(frozen=True)
class _LabelSnapshot:
    text: str
    point: tuple[float, float, float]
    offset: tuple[float, float]
    color: tuple[float, float, float]
    source_font_size: int | None


def _labels_snapshot(view, source_size) -> list[_LabelSnapshot]:
    labels = []
    molecule = view.molecule
    fixed = ((molecule.metadata.get("crystal_figure_state") or {}).get("label_offsets") or {}) if molecule is not None else {}
    label_ids = getattr(view, "_crystal_label_ids", ())
    for item in list(getattr(view, "label_items", [])):
        if molecule is None or not item.actor.GetVisibility() or not 0 <= item.index < len(molecule.atoms):
            continue
        text = str(item.mapper.GetInput() or "")
        if not text:
            continue
        point = tuple(molecule.atoms[item.index].pos())
        source_x, source_y = _project(view.renderer, point)
        label_x, label_y = item.actor.GetPosition()
        offset = ((label_x - source_x) / source_size[0], (label_y - source_y) / source_size[1])
        prop = item.mapper.GetTextProperty()
        manual = item.index < len(label_ids) and label_ids[item.index] in fixed
        labels.append(_LabelSnapshot(text, point, offset, tuple(prop.GetColor()), None if manual else prop.GetFontSize()))
    for label, point in getattr(view, "_crystal_measurement_labels", []):
        if label.actor.GetVisibility() and label.mapper.GetInput():
            prop = label.mapper.GetTextProperty()
            source_x, source_y = _project(view.renderer, point)
            label_x, label_y = label.actor.GetPosition()
            offset = ((label_x - source_x) / source_size[0], (label_y - source_y) / source_size[1])
            labels.append(_LabelSnapshot(str(label.mapper.GetInput()), point, offset, tuple(prop.GetColor()), prop.GetFontSize()))
    return labels


def _rgb_capture(window) -> np.ndarray:
    from vtkmodules.util.numpy_support import vtk_to_numpy

    window.Render()
    capture = vtkWindowToImageFilter()
    capture.SetInput(window)
    capture.SetInputBufferTypeToRGB()
    capture.ReadFrontBufferOff()
    capture.Update()
    data = capture.GetOutput()
    width, height, _ = data.GetDimensions()
    scalars = data.GetPointData().GetScalars()
    if scalars is None or width < 1 or height < 1:
        raise RuntimeError("The export renderer did not produce an image.")
    rgb = vtk_to_numpy(scalars).reshape(height, width, -1)[:, :, :3]
    return np.ascontiguousarray(np.flipud(rgb))


def _font_omissions(font: QtGui.QFont, texts: list[str]) -> list[str]:
    missing = []
    for text in dict.fromkeys(texts):
        layout = QtGui.QTextLayout(text, font)
        layout.beginLayout()
        while (line := layout.createLine()).isValid():
            line.setLineWidth(1e8)
        layout.endLayout()
        if any(0 in run.glyphIndexes() for run in layout.glyphRuns()):
            missing.append(text)
    return missing


def wrap_legend(entries, font, width):
    """Fit multi-word scientific legend entries to the available figure width."""
    metrics = QtGui.QFontMetrics(font)
    rows = []
    for text, color in entries:
        line = ""
        for word in text.split():
            candidate = f"{line} {word}" if line else word
            if line and metrics.horizontalAdvance(candidate) > width:
                rows.append((line, color))
                line = word
            else:
                line = candidate
        if line:
            rows.append((line, color))
    return rows


def capture_crystal_figure_png(
    view, settings: CrystalFigureExportSettings, *,
    angstrom_per_mm: float | None = None, include_contact_legend: bool = True,
    include_shared_field_legend: bool = True,
) -> QtGui.QImage:
    """Capture one immutable scene on the GUI thread with physical-size labels.

    All props, mapper data, labels and the camera are copied before rendering.
    No Qt events are processed, so worker commits and user input cannot enter
    the captured frame. The returned image owns its pixel memory.
    """
    application = QtWidgets.QApplication.instance()
    if application is None or QtCore.QThread.currentThread() != application.thread():
        raise RuntimeError("Crystal figure capture requires the GUI thread.")
    options = settings.clipped()
    source_width, source_height = view.render_window.GetSize()
    if source_width < 1 or source_height < 1:
        raise RuntimeError("Display the molecular view before exporting its figure.")
    width, height = options.pixel_dimensions(aspect=source_width / source_height)
    margin = round(options.margin_mm / 25.4 * options.dpi)
    inner_width, inner_height = width - 2 * margin, height - 2 * margin
    if min(inner_width, inner_height) < 1:
        raise ValueError("Figure margins leave no area for the structure.")

    label_items = list(getattr(view, "label_items", []))
    excluded = {id(item.actor) for item in label_items}
    excluded.update(id(label.actor) for label, _ in getattr(view, "_crystal_measurement_labels", []))
    legend = list(getattr(view, "_crystal_legend_labels", []))
    excluded.update(id(label.actor) for label in legend)
    excluded.update(id(bar) for bar in getattr(view, "_crystal_external_field_bars", ()))
    excluded.update(id(label) for label in getattr(view, "_crystal_analysis_legend_props", ()))
    field_legends = list(dict.fromkeys(
        legend for legend in getattr(view, "_crystal_external_field_legends", ())
        if include_shared_field_legend or legend.shared_key is None
    ))
    legend_text = [(str(label.mapper.GetInput()), tuple(label.mapper.GetTextProperty().GetColor())) for label in legend
                   if include_contact_legend and label.actor.GetVisibility()]
    if include_contact_legend:
        legend_text.extend(getattr(view, "_crystal_analysis_legends", ()))
    analysis_caption = ""
    if getattr(view, "_crystal_analysis_legends", None):
        from molecule_editor.crystal.analysis_layers import describe_analysis_layers

        analysis_caption = "\n".join(
            describe_analysis_layers(view.molecule, getattr(view, "_crystal_energy_scale_overrides", {})))
    font = QtGui.QFont("Arial")
    font.setPixelSize(max(1, round(options.font_size_pt * options.dpi / 72.0)))
    legend_row_height = QtGui.QFontMetricsF(font).height() * 1.2
    legend_text = wrap_legend(legend_text, font, inner_width - legend_row_height * 0.3)
    legend_height = round(legend_row_height * (len(legend_text) + 0.4)) if legend_text else 0
    field_legend_height = round(legend_row_height * 3 * len(field_legends))
    legend_height += field_legend_height
    content_height = inner_height - legend_height
    if content_height < 1:
        raise ValueError("Figure margins and legend leave no area for the structure.")
    fingerprints = [layer for layer in crystal_fields(view.molecule)
                    if layer["display"]["visible"] and verified_hirshfeld(layer)]
    plot_side = min(inner_width // 2, content_height // max(1, len(fingerprints))) if fingerprints else 0
    if fingerprints and plot_side < 140:
        raise ValueError("図の寸法を広げ、fingerprintの軸と凡例の領域を確保してください。")
    structure_width = inner_width - plot_side
    excluded.update(id(actor) for actor in getattr(view, "selection_actors", []))
    excluded.update(id(actor) for actor in getattr(view, "_crystal_highlight_actors", []))
    layers = getattr(view, "scene_layers", None)
    if layers is not None:
        excluded.update(id(actor) for actor in layers.actors(SceneLayer.SELECTION))
    labels = _labels_snapshot(view, (source_width, source_height))
    camera = vtk.vtkCamera()
    camera.DeepCopy(view.renderer.GetActiveCamera())
    if angstrom_per_mm is not None:
        from molecule_editor.crystal.comparison_figure import comparison_parallel_scale

        camera.ParallelProjectionOn()
        camera.SetParallelScale(comparison_parallel_scale(content_height, options.dpi, angstrom_per_mm))
    props = []
    collection = view.renderer.GetViewProps()
    collection.InitTraversal()
    for _ in range(collection.GetNumberOfItems()):
        prop = collection.GetNextProp()
        if prop.GetVisibility() and id(prop) not in excluded:
            width_px = options.line_width_pt * options.dpi / 72.0
            frozen = _freeze_prop(prop, outline_width=width_px)
            if isinstance(frozen, vtk.vtkActor):
                frozen.GetProperty().SetLineWidth(width_px)
            props.append(frozen)

    renderer = vtk.vtkRenderer()
    renderer.SetActiveCamera(camera)
    renderer.SetViewport(margin / width, (margin + legend_height) / height,
                         (margin + structure_width) / width, (height - margin) / height)
    renderer.SetUseFXAA(bool(view.renderer.GetUseFXAA()))
    renderer.SetTwoSidedLighting(view.renderer.GetTwoSidedLighting())
    has_translucency = any(prop.HasTranslucentPolygonalGeometry() for prop in props)
    if has_translucency:
        quality = get_rendering_quality_preset("publication_export")
        renderer.UseDepthPeelingOn()
        renderer.SetMaximumNumberOfPeels(quality.maximum_number_of_peels)
        renderer.SetOcclusionRatio(quality.occlusion_ratio)
    for prop in props:
        if hasattr(prop, "SetCamera"):
            prop.SetCamera(camera)
        renderer.AddViewProp(prop)
    lights = view.renderer.GetLights()
    lights.InitTraversal()
    for _ in range(lights.GetNumberOfItems()):
        light = vtkLight()
        light.DeepCopy(lights.GetNextItem())
        renderer.AddLight(light)

    window = vtkRenderWindow()
    window.SetOffScreenRendering(1)
    window.SetMultiSamples(0)
    window.SetAlphaBitPlanes(1)
    window.SetSize(width, height)
    window.AddRenderer(renderer)
    try:
        renderer.SetBackground(1.0, 1.0, 1.0)
        white = _rgb_capture(window)
        depth_peeling = bool(renderer.GetLastRenderingUsedDepthPeeling())
        if options.transparent_background:
            renderer.SetBackground(0.0, 0.0, 0.0)
            black = _rgb_capture(window).astype(np.float32) / 255.0
            depth_peeling = depth_peeling and bool(renderer.GetLastRenderingUsedDepthPeeling())
            alpha = np.clip(1.0 - np.mean(white.astype(np.float32) / 255.0 - black, axis=2), 0.0, 1.0)
            rgb = np.divide(black, alpha[:, :, None], out=np.zeros_like(black), where=alpha[:, :, None] > 1e-6)
            pixels = np.round(np.clip(np.dstack((rgb, alpha)), 0.0, 1.0) * 255).astype(np.uint8)
        else:
            pixels = np.dstack((white, np.full((height, width), 255, dtype=np.uint8)))
        image = QtGui.QImage(pixels.data, width, height, int(pixels.strides[0]), QtGui.QImage.Format_RGBA8888).copy()
        # The image border is the physical margin even when the render window's
        # clear color differs from its inset renderer's clear color.
        overlapping_labels = []
        painter = QtGui.QPainter(image)
        try:
            painter.setCompositionMode(QtGui.QPainter.CompositionMode_Source)
            border = QtCore.Qt.transparent if options.transparent_background else QtCore.Qt.white
            for rect in (QtCore.QRect(0, 0, width, margin), QtCore.QRect(0, height - margin - legend_height, width, margin + legend_height),
                         QtCore.QRect(0, margin, margin, content_height), QtCore.QRect(width - margin, margin, margin, content_height)):
                painter.fillRect(rect, border)
            if fingerprints:
                painter.fillRect(QtCore.QRect(margin + structure_width, margin, plot_side, content_height), border)
            painter.setCompositionMode(QtGui.QPainter.CompositionMode_SourceOver)
            painter.setRenderHint(QtGui.QPainter.TextAntialiasing)
            painter.setFont(font)
            painter.setClipRect(margin, margin, structure_width, content_height)
            viewport_scale = min(structure_width / source_width, content_height / source_height)
            occupied = []
            for label in sorted(labels, key=lambda entry: entry.source_font_size is not None):
                anchor_x, anchor_y = _project(renderer, label.point)
                anchor_y = height - anchor_y
                scale = max(1.0, font.pixelSize() / (label.source_font_size * viewport_scale)) if label.source_font_size else 1.0
                x = anchor_x + label.offset[0] * structure_width * scale
                y = anchor_y - label.offset[1] * content_height * scale
                bounds = painter.fontMetrics().boundingRect(label.text)
                half_width, half_height = (bounds.width() + 2) / 2, (bounds.height() + 2) / 2
                rect = QtCore.QRectF(x - half_width, y - half_height, 2 * half_width, 2 * half_height)
                if label.source_font_size:
                    gap = font.pixelSize() * 0.4
                    candidates = ((x, y), (anchor_x + half_width + gap, anchor_y - half_height - gap),
                                  (anchor_x - half_width - gap, anchor_y - half_height - gap),
                                  (anchor_x, anchor_y + half_height + gap), (anchor_x, anchor_y - 3 * half_height - gap))
                    for cx, cy in candidates:
                        left = max(margin, min(cx - half_width, margin + structure_width - 2 * half_width))
                        top = max(margin, min(cy - half_height, height - margin - legend_height - 2 * half_height))
                        rect.moveTo(left, top)
                        if not any(rect.intersects(previous) for previous in occupied):
                            break
                    else:
                        overlapping_labels.append(label.text)
                occupied.append(rect.adjusted(-2, -2, 2, 2))
                painter.setPen(QtGui.QColor.fromRgbF(*label.color))
                painter.drawText(rect, QtCore.Qt.AlignCenter, label.text)
            if fingerprints:
                from molecule_editor.gui.crystal_hirshfeld import draw_fingerprint

                left = margin + structure_width
                top = margin + (content_height - len(fingerprints) * plot_side) / 2
                scale = plot_side / 480
                plot_font = QtGui.QFont(font)
                plot_font.setPixelSize(min(21, max(12, round(font.pixelSize() / scale))))
                painter.setClipRect(left, margin, plot_side, content_height)
                for row, layer in enumerate(fingerprints):
                    painter.save()
                    try:
                        painter.translate(left, top + row * plot_side)
                        painter.scale(scale, scale)
                        painter.setFont(plot_font)
                        draw_fingerprint(painter, QtCore.QRectF(0, 0, 480, 480), layer)
                    finally:
                        painter.restore()
            painter.setClipRect(margin, height - margin - legend_height, inner_width, legend_height)
            for row, (text, color) in enumerate(reversed(legend_text)):
                painter.setPen(QtGui.QColor.fromRgbF(*color))
                painter.drawText(QtCore.QPointF(margin + legend_row_height * 0.3, height - margin - legend_row_height * (row + 0.45)), text)
            if field_legends:
                from molecule_editor.gui.crystal_external_field_view import draw_field_legend

                top = height - margin - legend_height
                for row, field_legend in enumerate(field_legends):
                    draw_field_legend(painter, field_legend, margin, top + row * 3 * legend_row_height,
                                      inner_width, legend_row_height)
        finally:
            painter.end()
        dots_per_meter = round(options.dpi / 0.0254)
        image.setDotsPerMeterX(dots_per_meter)
        image.setDotsPerMeterY(dots_per_meter)
        omitted = _font_omissions(font, [label.text for label in labels] + [text for text, _ in legend_text])
        if omitted:
            image.setText("Molevia font substitutions", " / ".join(omitted))
        if overlapping_labels:
            image.setText("Molevia overlapping labels", " / ".join(dict.fromkeys(overlapping_labels)))
        if has_translucency:
            mode = "depth peeling" if depth_peeling else "VTK fallback blending"
            image.setText("Molevia translucency", mode)
        if getattr(view, "_crystal_external_field_actors", None):
            from molecule_editor.crystal.comparison_figure import describe_crystal_fields

            image.setText("Molevia external crystal fields", "\n".join(describe_crystal_fields(view.molecule)))
        if fingerprints:
            from molecule_editor.crystal.comparison_figure import describe_hirshfeld

            image.setText("Molevia Hirshfeld caption", "\n".join(describe_hirshfeld(layer) for layer in fingerprints))
        if analysis_caption:
            image.setText("Molevia crystal analyses caption", analysis_caption)
        return image
    finally:
        window.Finalize()


def write_crystal_figure_png(view, path: str | Path, settings: CrystalFigureExportSettings) -> QtGui.QImage:
    image = capture_crystal_figure_png(view, settings)
    if not image.save(str(path), "PNG"):
        raise OSError(f"Could not write crystal figure PNG to {path}")
    return image
