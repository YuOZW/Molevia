from __future__ import annotations

"""Preferences and lifecycle helpers for policy-controlled QVTK prewarming."""

from PySide6 import QtWidgets

from molecule_editor.config.constants import DEFAULT_VTK_PREWARM_POLICY, VTK_PREWARM_POLICIES, VTK_PREWARM_POLICY_LABELS
from molecule_editor.gui.vtk_prewarm import normalize_vtk_prewarm_policy


def add_vtk_prewarm_preferences_row(
    layout: QtWidgets.QFormLayout,
    app_settings: object,
) -> QtWidgets.QComboBox:
    combo = QtWidgets.QComboBox()
    for mode in VTK_PREWARM_POLICIES:
        combo.addItem(VTK_PREWARM_POLICY_LABELS[mode], mode)
    current = normalize_vtk_prewarm_policy(getattr(app_settings, "vtk_prewarm_policy", DEFAULT_VTK_PREWARM_POLICY))
    index = combo.findData(current)
    if index >= 0:
        combo.setCurrentIndex(index)
    combo.setToolTip("空起動では3D表示を遅延し、待機時間や起動時ファイル解析中に準備します。")
    layout.addRow("3D表示の事前準備", combo)
    return combo


def apply_vtk_prewarm_preference(window: object, value: object) -> str:
    policy = normalize_vtk_prewarm_policy(value)
    controller = getattr(window, "_vtk_prewarm_controller", None)
    if controller is not None:
        controller.set_policy(policy)
    return policy


def shutdown_vtk_prewarm(window: object) -> None:
    controller = getattr(window, "_vtk_prewarm_controller", None)
    if controller is None:
        return
    try:
        controller.shutdown()
    except Exception:
        pass


__all__ = [
    "add_vtk_prewarm_preferences_row",
    "apply_vtk_prewarm_preference",
    "shutdown_vtk_prewarm",
]
