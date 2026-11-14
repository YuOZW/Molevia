from __future__ import annotations

"""GUI and VTK runtime snapshots for the consolidated diagnostics dialog."""

import os
from typing import Any

import PySide6
from PySide6 import QtCore, QtGui, QtWidgets


def _widget_label(widget: Any) -> str:
    if widget is None:
        return "none"
    name = ""
    object_name = getattr(widget, "objectName", None)
    if callable(object_name):
        try:
            name = str(object_name() or "")
        except Exception:
            name = ""
    return f"{type(widget).__name__}" + (f" (objectName={name})" if name else "")


def _geometry_text(rect: Any) -> str:
    if rect is None:
        return "unavailable"
    try:
        return f"x={rect.x()}, y={rect.y()}, width={rect.width()}, height={rect.height()}"
    except Exception:
        return "unavailable"


def qt_runtime_diagnostics_text(window: QtWidgets.QWidget) -> str:
    app = QtGui.QGuiApplication.instance()
    active_window = app.activeWindow() if app is not None else None
    focused_widget = app.focusWidget() if app is not None else None
    lines = [
        f"Qt version: {QtCore.qVersion()}",
        f"PySide version: {getattr(PySide6, '__version__', 'unknown')}",
        f"Qt platform plugin: {QtGui.QGuiApplication.platformName() or 'unknown'}",
        f"Requested QT_QPA_PLATFORM: {os.environ.get('QT_QPA_PLATFORM', '(unset)')}",
        f"Application has active window: {bool(active_window)}",
        f"Application GUI thread: {bool(app and QtCore.QThread.currentThread() == app.thread())}",
        f"Main window widget: {_widget_label(window)}",
        f"Active window: {_widget_label(active_window)}",
        f"Focused widget: {_widget_label(focused_widget)}",
    ]
    return "\n".join(lines)


def window_state_diagnostics_text(window: QtWidgets.QWidget) -> str:
    screen = window.screen() if hasattr(window, "screen") else None
    lines = [
        f"Visible: {bool(window.isVisible())}",
        f"Active: {bool(window.isActiveWindow())}",
        f"Minimized: {bool(window.isMinimized())}",
        f"Maximized: {bool(window.isMaximized())}",
        f"Fullscreen: {bool(window.isFullScreen())}",
        f"Client geometry: {_geometry_text(window.geometry())}",
        f"Frame geometry: {_geometry_text(window.frameGeometry())}",
        f"Device pixel ratio: {float(window.devicePixelRatioF()):.3f}",
    ]
    if screen is None:
        lines.append("Screen: unavailable")
    else:
        lines.extend(
            (
                f"Screen name: {screen.name() or 'unnamed'}",
                f"Screen geometry: {_geometry_text(screen.geometry())}",
                f"Available geometry: {_geometry_text(screen.availableGeometry())}",
                f"Logical DPI: {screen.logicalDotsPerInchX():.1f} x {screen.logicalDotsPerInchY():.1f}",
                f"Refresh rate: {screen.refreshRate():.1f} Hz",
            )
        )
    return "\n".join(lines)


def vtk_render_diagnostics_text(view: Any) -> str:
    widget = getattr(view, "vtk_widget", None)
    render_window = getattr(view, "render_window", None)
    if render_window is None and widget is not None:
        getter = getattr(widget, "GetRenderWindow", None)
        if callable(getter):
            render_window = getter()
    renderer = getattr(view, "renderer", None)
    interactor = getattr(view, "interactor", None)

    lines = [
        f"Molecule view: {_widget_label(view)}",
        f"VTK widget: {_widget_label(widget)}",
        f"Render window: {_widget_label(render_window)}",
        f"Renderer: {_widget_label(renderer)}",
        f"Interactor: {_widget_label(interactor)}",
    ]
    if render_window is not None:
        size_getter = getattr(render_window, "GetSize", None)
        if callable(size_getter):
            lines.append(f"Render size: {tuple(int(value) for value in size_getter())}")
        renderers_getter = getattr(render_window, "GetRenderers", None)
        if callable(renderers_getter):
            collection = renderers_getter()
            count_getter = getattr(collection, "GetNumberOfItems", None)
            if callable(count_getter):
                lines.append(f"Renderer count: {int(count_getter())}")
        if callable(getattr(render_window, "GetNeverRendered", None)):
            lines.append(f"Never rendered: {bool(render_window.GetNeverRendered())}")
    if interactor is not None and callable(getattr(interactor, "GetInitialized", None)):
        lines.append(f"Interactor initialized: {bool(interactor.GetInitialized())}")
    if renderer is not None:
        camera_created_query = getattr(renderer, "IsActiveCameraCreated", None)
        camera = None
        if not callable(camera_created_query):
            lines.append("Active camera: read-only initialization status unavailable")
        else:
            if not bool(camera_created_query()):
                lines.append("Active camera: not created")
            else:
                camera_getter = getattr(renderer, "GetActiveCamera", None)
                camera = camera_getter() if callable(camera_getter) else None
        if camera is not None:
            for label, getter_name in (
                ("Camera position", "GetPosition"),
                ("Camera focal point", "GetFocalPoint"),
                ("Camera view up", "GetViewUp"),
            ):
                getter = getattr(camera, getter_name, None)
                if callable(getter):
                    values = tuple(float(value) for value in getter())
                    lines.append(f"{label}: ({', '.join(f'{value:.4g}' for value in values)})")
    return "\n".join(lines)


__all__ = [
    "qt_runtime_diagnostics_text",
    "vtk_render_diagnostics_text",
    "window_state_diagnostics_text",
]
