"""Rigidly superimpose the visible geometry of two existing crystal panes."""

from __future__ import annotations

import numpy as np
from vtkmodules.vtkCommonMath import vtkMatrix4x4

from molecule_editor.gui.crystal_figure_png import _freeze_prop, _labels_snapshot
from molecule_editor.rendering.layers import SceneLayer
from molecule_editor.rendering.outlines import sync_outline_material


def build_comparison_overlay(view, reference, mobile, result, *, saved_camera=None) -> None:
    view._clear_crystal_measurement_annotations()
    rotation = np.asarray(result["rotation"], dtype=float)
    translation = np.asarray(result["translation"], dtype=float)
    affine = np.eye(4)
    affine[:3, :3] = rotation.T
    affine[:3, 3] = translation
    null = np.zeros(3)
    labels = set()
    for source, transform, shift, matrix_values in (
        (reference, np.eye(3), null, None), (mobile, rotation, translation, affine),
    ):
        source.settle_crystal_figure_rendering()
        excluded = {id(actor) for actor in source.scene_layers.actors(SceneLayer.SELECTION)}
        excluded.update(id(actor) for actor in source._crystal_highlight_actors)
        actors = source.renderer.GetViewProps()
        actors.InitTraversal()
        for _ in range(actors.GetNumberOfItems()):
            prop = actors.GetNextProp()
            if id(prop) in excluded or not prop.GetVisibility() or not prop.IsA("vtkProp3D"):
                continue
            frozen = _freeze_prop(prop)
            if matrix_values is not None:
                # Apply the alignment to the world transform, keeping model-local geometry and tensor axes exact.
                alignment = vtkMatrix4x4()
                alignment.DeepCopy(matrix_values.ravel())
                combined = vtkMatrix4x4()
                user = frozen.GetUserMatrix()
                if user is None:
                    combined.DeepCopy(alignment)
                else:
                    vtkMatrix4x4.Multiply4x4(alignment, user, combined)
                frozen.SetUserMatrix(combined)
                if frozen.IsA("vtkActor"):
                    style = frozen.GetProperty()
                    style.SetOpacity(style.GetOpacity() * 0.65)
                    sync_outline_material(frozen)
            view._add_actor(frozen)
            view._crystal_measurement_actors.append(frozen)
        size = source.render_window.GetSize()
        if min(size) > 0:
            for annotation in _labels_snapshot(source, size):
                point = tuple(np.asarray(annotation.point) @ transform + shift)
                key = annotation.text, tuple(round(value, 7) for value in point)
                if key not in labels:
                    view._add_crystal_figure_text(annotation.text, annotation.color, point)
                    labels.add(key)
    shared = set()
    for source in (reference, mobile):
        for label in source._crystal_legend_labels:
            color = tuple(label.mapper.GetTextProperty().GetColor())
            key = (str(label.mapper.GetInput()), color)
            if label.actor.GetVisibility() and key not in shared:
                view._add_crystal_figure_text(*key)
                shared.add(key)
    if saved_camera is None:
        view.renderer.ResetCamera()
        view._update_zoom_limits()
    else:
        view.restore_camera_state(saved_camera, render=False)
    view._update_label_positions()
    view._render()
