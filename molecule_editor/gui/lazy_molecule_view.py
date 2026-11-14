from __future__ import annotations

"""Lazy host for the VTK molecular viewport.

The main window builds this lightweight QWidget during startup.  The concrete
``VTKMoleculeView`` and its VTK/OpenGL dependencies are imported only when a
3-D operation is first requested.  The host intentionally preserves the public
surface used by MainWindow actions so menus and toolbars can be connected
without constructing QVTK during an empty launch.
"""

from collections.abc import Callable, Mapping
from typing import Any, Optional

from PySide6 import QtCore, QtWidgets

from molecule_editor.config.constants import (
    BOND_ORDER_DISPLAY_MODES,
    COLOR_MODES,
    DEFAULT_MOLECULE_CAMERA_PROJECTION,
    DEFAULT_ROTATION_SENSITIVITY,
    DISPLAY_MODES,
    MO_MODES,
    STYLE_MODES,
)
from molecule_editor.core.startup_trace import startup_duration, startup_timer


# Values that MainWindow and its mixins may inspect before any molecule is
# displayed.  Keeping these on the host prevents a harmless state query from
# accidentally importing VTK.
_INITIAL_STATE: dict[str, Any] = {
    "molecule": None,
    "selected_atoms": [],
    "display_mode": DISPLAY_MODES[0],
    "color_mode": COLOR_MODES[0],
    "style_mode": STYLE_MODES[0],
    "bond_order_display_mode": BOND_ORDER_DISPLAY_MODES[0],
    "camera_projection_mode": DEFAULT_MOLECULE_CAMERA_PROJECTION,
    "outline_emphasis_enabled": False,
    "atom_label_mode": "none",
    "mo_mode": MO_MODES[0],
    "mo_opacity": 0.55,
    "mo_isovalue": 0.02,
    "selection_interaction_enabled": True,
    "allow_double_click_component_selection": True,
    "allow_double_click_clear_selection": True,
    "double_click_clear_anywhere": False,
    "axes_visible": True,
    "crystal_cell_visible": True,
    "crystal_hbond_visible": False,
    "crystal_short_contact_visible": False,
    "crystal_halogen_visible": False,
    "crystal_pi_visible": False,
    "crystal_ch_pi_visible": False,
    "crystal_custom_contact_visible": False,
    "crystal_custom_contacts": [],
    "crystal_highlight_contact_visible": False,
    "crystal_highlight_contacts": [],
    "crystal_ellipsoid_visible": False,
    "crystal_ellipsoid_probability": 50,
    "crystal_ellipsoid_style": "solid",
    "crystal_miller_plane": None,
    "crystal_void_visible": False,
    "crystal_void_probe_radius": 1.2,
    "crystal_void_grid": 28,
    "crystal_void_threshold": 0.0,
    "crystal_void_surface_style": "surface",
    "crystal_polyhedra_enabled": False,
    "crystal_morphology_visible": False,
    "begin_edit_callback": None,
    "atom_click_edit_callback": None,
    "_selection_changed_reason": "",
    "_selection_changed_previous_count": 0,
}

# Attribute names that represent methods rather than optional state.  Returning
# a deferred callable keeps QAction/Signal connections lazy.  Other unknown
# attributes are resolved from the concrete view, which is appropriate once a
# feature actually requests them.
_DEFERRED_METHODS = {
    "initialize",
    "begin_edit",
    "reset_interaction_state",
    "set_molecule",
    "set_default_camera_projection_for_molecule",
    "set_mo_mode",
    "set_axes_visible",
    "camera_state",
    "restore_camera_state",
    "set_view_center",
    "center_on_molecule",
    "view_is_centered_on_molecule",
    "set_mo_opacity",
    "set_mo_isovalue",
    "refresh_scene",
    "normalize_selection",
    "select_molecule_containing_atom",
    "clear_selection",
    "select_all_atoms",
    "invert_selection",
    "set_selected_bond_order",
    "preview_geometry_after_edit",
    "update_geometry_after_edit",
    "attach_cube",
    "clear_cube_display",
    "current_view_center",
    "refresh_mo_display",
    "set_force_arrows",
    "clear_force_arrows",
    "set_dipole_arrow",
    "clear_dipole_arrow",
    "set_display_mode",
    "set_color_mode",
    "set_style_mode",
    "set_bond_order_display_mode",
    "set_atom_label_mode",
    "set_outline_emphasis_enabled",
    "set_force_interactive_atom_quality",
    "set_crystal_cell_visible",
    "set_crystal_interaction_layer",
    "set_crystal_custom_contacts",
    "clear_crystal_custom_contacts",
    "set_crystal_highlight_contacts",
    "set_crystal_ellipsoid_visible",
    "set_crystal_ellipsoid_probability",
    "set_crystal_ellipsoid_style",
    "set_crystal_void_visible",
    "set_crystal_polyhedra_enabled",
    "set_crystal_morphology_visible",
    "set_crystal_miller_plane",
    "clear_crystal_miller_plane",
    "refresh_crystal_overlay",
    "_request_crystal_overlay_category_refresh",
    "_set_selected_atoms",
    "_render",
}


class LazyMoleculeViewHost(QtWidgets.QWidget):
    """A QWidget-compatible facade that creates ``VTKMoleculeView`` on demand."""

    selection_changed = QtCore.Signal()
    molecule_modified = QtCore.Signal()
    view_center_changed = QtCore.Signal(object)
    view_initialized = QtCore.Signal(object)

    def __init__(
        self,
        parent: Optional[QtWidgets.QWidget] = None,
        *,
        placeholder_text: str = "構造を開くと3D表示を初期化します。",
    ) -> None:
        super().__init__(parent)
        object.__setattr__(self, "_lazy_assignment_ready", False)
        object.__setattr__(self, "_view", None)
        object.__setattr__(self, "_pending_state", self._copy_initial_state())
        object.__setattr__(self, "_rotation_sensitivity", float(DEFAULT_ROTATION_SENSITIVITY))
        object.__setattr__(self, "_rotation_mouse_button", "right")
        object.__setattr__(self, "_wheel_zoom_factor", 1.055)
        object.__setattr__(self, "_creating_view", False)
        object.__setattr__(self, "_initialization_observer", None)

        self.setObjectName("lazy_molecule_view_host")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        placeholder = QtWidgets.QLabel(placeholder_text, self)
        placeholder.setObjectName("lazy_molecule_view_placeholder")
        placeholder.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        placeholder.setWordWrap(True)
        layout.addWidget(placeholder, 1)
        object.__setattr__(self, "_host_layout", layout)
        object.__setattr__(self, "_placeholder", placeholder)
        object.__setattr__(self, "_lazy_assignment_ready", True)

    @staticmethod
    def _copy_initial_state() -> dict[str, Any]:
        copied: dict[str, Any] = {}
        for key, value in _INITIAL_STATE.items():
            if isinstance(value, list):
                copied[key] = list(value)
            elif isinstance(value, dict):
                copied[key] = dict(value)
            else:
                copied[key] = value
        return copied

    def set_initialization_observer(self, callback: Callable[[str], None] | None) -> None:
        """Install a lightweight observer used by the prewarm controller."""

        object.__setattr__(self, "_initialization_observer", callback)

    def _notify_initialization_observer(self, phase: str) -> None:
        callback = object.__getattribute__(self, "_initialization_observer")
        if callable(callback):
            try:
                callback(str(phase))
            except Exception:
                pass

    @property
    def is_initialized(self) -> bool:
        return object.__getattribute__(self, "_view") is not None

    @property
    def concrete_view(self) -> object | None:
        return object.__getattribute__(self, "_view")

    @property
    def vtk_widget(self) -> QtWidgets.QWidget:
        view = object.__getattribute__(self, "_view")
        if view is None:
            # The host itself is a valid drag/drop target before QVTK exists.
            return self
        return view.vtk_widget

    @property
    def renderer(self) -> object:
        return self.ensure_view().renderer

    @property
    def render_window(self) -> object:
        return self.ensure_view().render_window

    @property
    def interactor(self) -> object:
        return self.ensure_view().interactor

    @property
    def style(self) -> object:
        return self.ensure_view().style

    def ensure_view(self) -> object:
        """Return the concrete view, constructing it exactly once."""

        current = object.__getattribute__(self, "_view")
        if current is not None:
            self._notify_initialization_observer("reuse")
            return current
        self._notify_initialization_observer("materialize")
        if object.__getattribute__(self, "_creating_view"):
            raise RuntimeError("VTKMoleculeView construction was re-entered")

        object.__setattr__(self, "_creating_view", True)
        total_started = startup_timer()
        try:
            import_started = startup_timer()
            from molecule_editor.gui.molecule_view import VTKMoleculeView

            startup_duration("lazy_molecule_view.import_concrete_view", import_started)
            construct_started = startup_timer()
            view = VTKMoleculeView(self)
            startup_duration("lazy_molecule_view.construct_concrete_view", construct_started)
            object.__setattr__(self, "_view", view)

            view.molecule_modified.connect(self.molecule_modified.emit)
            view.selection_changed.connect(self.selection_changed.emit)
            view.view_center_changed.connect(self.view_center_changed.emit)

            pending = dict(object.__getattribute__(self, "_pending_state"))
            for name, value in pending.items():
                try:
                    setattr(view, name, value)
                except (AttributeError, RuntimeError, TypeError):
                    continue

            try:
                view.set_camera_projection_mode(
                    str(pending.get("camera_projection_mode") or DEFAULT_MOLECULE_CAMERA_PROJECTION),
                    render=False,
                )
            except Exception:
                pass
            try:
                view.set_rotation_sensitivity(object.__getattribute__(self, "_rotation_sensitivity"))
                view.style.set_rotation_mouse_button(object.__getattribute__(self, "_rotation_mouse_button"))
                view.style.set_wheel_zoom_factor(object.__getattribute__(self, "_wheel_zoom_factor"))
            except Exception:
                pass

            placeholder = object.__getattribute__(self, "_placeholder")
            layout = object.__getattribute__(self, "_host_layout")
            layout.replaceWidget(placeholder, view)
            placeholder.hide()
            placeholder.deleteLater()
            object.__setattr__(self, "_placeholder", None)
            view.show()
            try:
                view.initialize()
            except Exception:
                # QVTK initialization is platform-specific; construction still
                # succeeds in offscreen/headless test environments.
                pass
            self.view_initialized.emit(view)
            startup_duration("lazy_molecule_view.ensure_view_total", total_started)
            return view
        finally:
            object.__setattr__(self, "_creating_view", False)


    def reset_interaction_state(self, *args: Any, **kwargs: Any) -> None:
        """Ignore menu/popup cleanup until a concrete interactor exists."""

        view = object.__getattribute__(self, "_view")
        if view is not None:
            view.reset_interaction_state(*args, **kwargs)

    def set_camera_projection_mode(self, mode: str, *, render: bool = True) -> None:
        view = object.__getattribute__(self, "_view")
        if view is None:
            object.__getattribute__(self, "_pending_state")["camera_projection_mode"] = str(mode)
            return
        view.set_camera_projection_mode(mode, render=render)

    def set_rotation_sensitivity(self, value: float) -> None:
        object.__setattr__(self, "_rotation_sensitivity", float(value))
        view = object.__getattribute__(self, "_view")
        if view is not None:
            view.set_rotation_sensitivity(value)

    def set_rotation_mouse_button(self, value: str) -> None:
        button = str(value or "right").lower()
        object.__setattr__(self, "_rotation_mouse_button", button if button in {"left", "right"} else "right")
        view = object.__getattribute__(self, "_view")
        if view is not None:
            view.style.set_rotation_mouse_button(object.__getattribute__(self, "_rotation_mouse_button"))

    def set_wheel_zoom_factor(self, value: float) -> None:
        object.__setattr__(self, "_wheel_zoom_factor", max(1.005, min(float(value), 2.0)))
        view = object.__getattribute__(self, "_view")
        if view is not None:
            view.style.set_wheel_zoom_factor(value)

    def shutdown_vtk(self) -> None:
        view = object.__getattribute__(self, "_view")
        if view is not None:
            view.shutdown_vtk()

    def _deferred_method(self, name: str) -> Callable[..., Any]:
        def invoke(*args: Any, **kwargs: Any) -> Any:
            return getattr(self.ensure_view(), name)(*args, **kwargs)

        invoke.__name__ = name
        return invoke

    def __getattr__(self, name: str) -> Any:
        try:
            pending = object.__getattribute__(self, "_pending_state")
        except AttributeError:
            raise AttributeError(name) from None
        view = object.__getattribute__(self, "_view")
        if view is not None:
            return getattr(view, name)
        if name in pending:
            return pending[name]
        if name in _DEFERRED_METHODS:
            return self._deferred_method(name)
        # Unknown public members are feature-specific.  Accessing one means the
        # caller genuinely needs the 3-D view, so resolve it lazily here.
        if not name.startswith("_"):
            return getattr(self.ensure_view(), name)
        raise AttributeError(name)

    def __setattr__(self, name: str, value: Any) -> None:
        try:
            ready = bool(object.__getattribute__(self, "_lazy_assignment_ready"))
        except AttributeError:
            ready = False
        if name.startswith("_") or not ready:
            super().__setattr__(name, value)
            return
        view = object.__getattribute__(self, "_view")
        if view is not None and hasattr(view, name):
            setattr(view, name, value)
            return
        object.__getattribute__(self, "_pending_state")[name] = value

    def pending_state(self) -> Mapping[str, Any]:
        """Return a read-only-style copy for diagnostics and tests."""

        return dict(object.__getattribute__(self, "_pending_state"))
