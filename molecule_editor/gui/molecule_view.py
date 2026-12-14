from __future__ import annotations
from functools import lru_cache
import os
from typing import TYPE_CHECKING, Any, Callable, Iterable, List, Optional, Sequence, Tuple
from PySide6 import QtCore, QtGui, QtWidgets
from molecule_editor.rendering.vtk_cells import set_cell_array_from_legacy
from molecule_editor.vtk_backend import ensure_vtk_rendering_backend_registered
from molecule_editor.config.constants import (
    BOND_ORDER_DISPLAY_MODES,
    CAMERA_PROJECTION_MODES,
    DEFAULT_CRYSTAL_CAMERA_PROJECTION,
    DEFAULT_MOLECULE_CAMERA_PROJECTION,
    COLOR_MODES,
    DISPLAY_MODES,
    LABEL_FONT_SCALE,
    LABEL_MIN_FONT_SIZE,
    LABEL_MAX_FONT_SIZE,
    LABEL_OCCLUSION_EPSILON,
    MAX_CAMERA_DISTANCE_FACTOR,
    MIN_CAMERA_DISTANCE_FACTOR,
    MAX_PARALLEL_SCALE_FACTOR,
    MIN_PARALLEL_SCALE_FACTOR,
    MO_MODES,
    RAY_PICK_MIN_SCREEN_PIXELS,
    RAY_PICK_RADIUS_FACTOR,
    SELECTION_HIGHLIGHT_COLOR,
    SELECTION_HIGHLIGHT_OPACITY,
    SELECTION_HIGHLIGHT_RADIUS_FACTOR,
    SELECTION_HIGHLIGHT_RADIUS_PAD,
    STYLE_MODES,
    DEFAULT_ROTATION_SENSITIVITY,
    EXPORT_GLYPH_PHI_RESOLUTION,
    EXPORT_GLYPH_THETA_RESOLUTION,
)
from molecule_editor.core.arrays import molecule_positions
from molecule_editor.core.geometry_stats import get_molecule_geometry_stats, mark_molecule_geometry_changed
from molecule_editor.core.models import Bond, CubeData, Molecule, normalize_bond_order
from molecule_editor.core.performance import perf_event, perf_span, perf_traced_method
from molecule_editor.core.startup_trace import startup_call, startup_duration, startup_timer
from molecule_editor.gui.camera_state import apply_camera_state, capture_camera_state
from molecule_editor.gui.molecule_view_lod import InteractionLodMixin
from molecule_editor.gui.molecule_view_rendering import RenderRequestCoalescingMixin
from molecule_editor.gui.molecule_view_viewport_responsiveness import ViewportResponsivenessMixin
from molecule_editor.gui.molecule_view_large_scene_lod import LargeSceneRenderLodMixin; from molecule_editor.rendering.lod_actors import build_interactive_bond_lod_actor
from molecule_editor.gui.molecule_view_geometry_refresh import GeometryOnlyRefreshMixin
from molecule_editor.gui.molecule_view_dirty_refresh import DirtyRefreshMixin
from molecule_editor.gui.molecule_view_visual_modes import MoleculeViewVisualModeMixin
from molecule_editor.gui.view_center_throttle import ViewCenterThrottle
from molecule_editor.rendering.quality import apply_rendering_quality_preset
from molecule_editor.rendering.large_scene_lod import LargeSceneLodPolicy, large_scene_lod_policy
from molecule_editor.rendering.layers import SceneLayer, SceneLayerRegistry
from molecule_editor.rendering.actor_registry import ActorRegistry
from molecule_editor.rendering.scene_builder import SceneActorBundle, compact_actors, molecule_scene_spec_from_state, sync_bundle_to_layers
from molecule_editor.utils.geometry import clamp, rodrigues_rotate, unit_vector
from molecule_editor.gui.molecule_view_crystal_overlays import CrystalOverlayMixin
from molecule_editor.gui.molecule_view_labels_export import LabelExportMixin
from molecule_editor.gui.molecule_view_arrows import ArrowOverlayMixin
from molecule_editor.gui.molecule_view_figure import FigurePresentationMixin, figure_presentation
from molecule_editor.utils.lazy_numpy import np
from molecule_editor.utils.lazy_vtk import vtk
if TYPE_CHECKING:
    from molecule_editor.rendering.labels import LabelItem
from molecule_editor.gui.vtk_view_dependencies import load_vtk_view_classes
SECONDARY_SELECTION_HIGHLIGHT_COLOR = (1.0, 0.18, 0.12)
SECONDARY_SELECTION_HIGHLIGHT_OPACITY = 0.48
@lru_cache(maxsize=1)
def _rendering_atoms_module() -> Any:
    from molecule_editor.rendering import atoms
    return atoms
@lru_cache(maxsize=1)
def _rendering_bonds_module() -> Any:
    from molecule_editor.rendering import bonds
    return bonds
@lru_cache(maxsize=1)
def _rendering_orbitals_module() -> Any:
    from molecule_editor.rendering import orbitals
    return orbitals
@lru_cache(maxsize=1)
def _rendering_styles_module() -> Any:
    from molecule_editor.rendering import styles
    return styles
@lru_cache(maxsize=1)
def _numpy_support_module() -> Any:
    from vtkmodules.util import numpy_support
    return numpy_support
def _make_atom_glyph_actor(*args: Any, **kwargs: Any) -> tuple[Any, Any, Any]:
    return _rendering_atoms_module().make_atom_glyph_actor(*args, **kwargs)
def _make_atom_polydata_silhouette_actor(*args: Any, **kwargs: Any) -> Any:
    return _rendering_atoms_module().make_atom_polydata_silhouette_actor(*args, **kwargs)
def _make_batched_bond_actor(*args: Any, **kwargs: Any) -> Any:
    return _rendering_bonds_module().make_batched_bond_actor(*args, **kwargs)
def _make_batched_bond_silhouette_actor(*args: Any, **kwargs: Any) -> Any:
    return _rendering_bonds_module().make_batched_bond_silhouette_actor(*args, **kwargs)
def _make_cube_contour_actors(*args: Any, **kwargs: Any) -> list[Any]:
    return _rendering_orbitals_module().make_cube_contour_actors(*args, **kwargs)
def _make_cube_point_cloud_actors(*args: Any, **kwargs: Any) -> list[Any]:
    return _rendering_orbitals_module().make_cube_point_cloud_actors(*args, **kwargs)
def _atom_radius(symbol: str, display_mode: str) -> float:
    return float(_rendering_styles_module().atom_radius(symbol, display_mode))
def _glyph_resolution_for_molecule(molecule: Molecule, high_quality: bool) -> tuple[int, int]:
    theta, phi = _rendering_styles_module().glyph_resolution_for_molecule(molecule, high_quality)
    return int(theta), int(phi)
def _numpy_to_vtk(*args: Any, **kwargs: Any) -> Any:
    return _numpy_support_module().numpy_to_vtk(*args, **kwargs)
def _numpy_to_vtk_id_type_array(*args: Any, **kwargs: Any) -> Any:
    return _numpy_support_module().numpy_to_vtkIdTypeArray(*args, **kwargs)
def _camera_projection_default_for_molecule(mol: Optional[Molecule]) -> str:
    if mol is None:
        return DEFAULT_MOLECULE_CAMERA_PROJECTION
    try:
        from molecule_editor.core.documents import is_crystal_document
        if is_crystal_document(mol):
            return DEFAULT_CRYSTAL_CAMERA_PROJECTION
    except Exception:
        metadata = getattr(mol, "metadata", {}) or {}
        if metadata.get("crystal_view") or str(getattr(mol, "source_format", "") or "").lower() == "cif":
            return DEFAULT_CRYSTAL_CAMERA_PROJECTION
    return DEFAULT_MOLECULE_CAMERA_PROJECTION

def _camera_projection_for_molecule(mol: Optional[Molecule]) -> str:
    metadata = getattr(mol, "metadata", {}) or {}
    mode = str(metadata.get("camera_projection_mode") or "")
    if mode in CAMERA_PROJECTION_MODES:
        return mode
    return _camera_projection_default_for_molecule(mol)

class VTKMoleculeView(CrystalOverlayMixin, ViewportResponsivenessMixin, RenderRequestCoalescingMixin, LabelExportMixin, ArrowOverlayMixin, DirtyRefreshMixin, GeometryOnlyRefreshMixin, LargeSceneRenderLodMixin, InteractionLodMixin, MoleculeViewVisualModeMixin, FigurePresentationMixin, QtWidgets.QWidget):
    selection_changed = QtCore.Signal()
    molecule_modified = QtCore.Signal()
    view_center_changed = QtCore.Signal(object)

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        _startup_total = startup_timer(); _startup_stage = startup_timer(); super().__init__(parent); startup_duration("molecule_view.qwidget_base", _startup_stage); _startup_stage = startup_timer()
        # QVTKRenderWindowInteractor creates its render window during
        # construction, so the concrete OpenGL backend must be registered first.
        ensure_vtk_rendering_backend_registered()
        (
            qvtk_widget_class,
            orientation_marker_class,
            axes_actor_class,
            renderer_class,
            interactor_style_class,
        ) = load_vtk_view_classes()
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.vtk_widget = qvtk_widget_class(self)
        self.vtk_widget.setObjectName("molecule_view_canvas")
        # The molecular canvas uses right-button mouse events for camera rotation.
        # Suppress Qt's context-menu event on the canvas so a short right click
        # cannot open a popup and leave VTK with a stale button/drag state.
        self.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.NoContextMenu)
        self.vtk_widget.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.NoContextMenu)
        self.vtk_widget.installEventFilter(self)
        layout.addWidget(self.vtk_widget); startup_duration("molecule_view.qvtk_widget", _startup_stage); _startup_stage = startup_timer()

        self.renderer = renderer_class()
        self.renderer.SetBackground(1.0, 1.0, 1.0)
        if hasattr(self.renderer, "SetBackgroundAlpha"):
            self.renderer.SetBackgroundAlpha(1.0)
        if hasattr(self.renderer, "UseFXAAOn"):
            self.renderer.UseFXAAOn()
        self._syncing_labels_before_render = False
        self._vtk_is_shutting_down = False
        self._init_render_coalescing()
        self._init_viewport_responsiveness()
        self._start_event_observer_id = self.renderer.AddObserver("StartEvent", self._sync_labels_before_render)

        self.render_window = self.vtk_widget.GetRenderWindow()
        self.render_window.SetAlphaBitPlanes(1)
        self.render_window.AddRenderer(self.renderer)
        apply_rendering_quality_preset(self.renderer, self.render_window, "balanced")

        self._atom_glyph_high_quality = True
        self._force_interactive_atom_quality = False
        self._static_quality_timer = QtCore.QTimer(self)
        self._static_quality_timer.setSingleShot(True)
        self._static_quality_timer.timeout.connect(self._switch_to_static_atom_quality)
        self._camera_interaction_active = False
        self._view_center_throttle = ViewCenterThrottle(interval_ms=100.0)
        self._view_center_flush_timer = QtCore.QTimer(self)
        self._view_center_flush_timer.setSingleShot(True)
        self._view_center_flush_timer.timeout.connect(self._flush_pending_view_center)
        self.style = interactor_style_class(
            self.renderer,
            self._on_pick_position,
            double_click_callback=self._on_double_click_position,
            interaction_started_callback=self._on_interaction_started,
            interaction_finished_callback=self._on_interaction_finished,
            camera_changed_callback=self._on_camera_changed,
            render_callback=lambda: self._render(source="wheel_zoom"),
        )
        self.style.set_rotation_sensitivity(DEFAULT_ROTATION_SENSITIVITY)
        if hasattr(self.style, "set_camera_callback_throttle_ms"):
            self.style.set_camera_callback_throttle_ms(100.0)
        self.interactor = self.render_window.GetInteractor()
        self.interactor.SetInteractorStyle(self.style); startup_duration("molecule_view.renderer_interactor", _startup_stage); _startup_stage = startup_timer()

        self.molecule: Optional[Molecule] = None
        self.display_mode = DISPLAY_MODES[0]
        self.color_mode = COLOR_MODES[0]
        self.style_mode = STYLE_MODES[0]
        self.bond_order_display_mode = BOND_ORDER_DISPLAY_MODES[0]
        self.camera_projection_mode = DEFAULT_MOLECULE_CAMERA_PROJECTION
        self.outline_emphasis_enabled = False
        self.mo_mode = MO_MODES[0]
        self.atom_label_mode = "none"
        self.allow_double_click_component_selection = self.allow_double_click_clear_selection = True
        self.double_click_clear_anywhere = False
        self.selection_interaction_enabled = True
        self._selection_changed_reason = ""
        self._selection_changed_previous_count = 0
        self.mo_opacity = 0.55
        self.mo_isovalue = 0.02
        self.begin_edit_callback: Optional[Callable[[], None]] = None
        # Editor callbacks can suppress normal atom selection.
        self.atom_click_edit_callback: Optional[Callable[[int], bool]] = None

        self.scene_layers = SceneLayerRegistry()
        self.actor_registry = ActorRegistry(self.renderer, self.scene_layers)
        self._scene_spec = None
        self._last_dirty_refresh_flags = None

        self.atom_actor: Optional[vtk.vtkActor] = None
        self.crystal_figure_presentation = None
        self._figure_atom_actors = []
        self._figure_atom_sources = []
        self._figure_atom_outlines = []
        self.atom_outline_actor: Optional[vtk.vtkActor] = None
        self.bond_outline_actors: List[vtk.vtkActor] = []
        self.bond_geometry_polydata = None; self.bond_geometry_n_lines = 0
        self._bond_geometry_effective_order_mode = self.bond_order_display_mode; self._geometry_refresh_signature = None
        self._outline_temporarily_hidden = False
        self.atom_polydata: Optional[vtk.vtkPolyData] = None
        self.atom_glyph_source: Optional[vtk.vtkSphereSource] = None
        self.bond_actors: List[vtk.vtkActor] = []
        self.interactive_bond_actors: List[vtk.vtkActor] = []
        self._interactive_bond_lod_enabled = False
        self._large_scene_lod_policy: LargeSceneLodPolicy | None = None
        self.crystal_cell_actor: Optional[vtk.vtkActor] = None
        self.crystal_cell_visible = True
        self.crystal_overlay_actors: List[vtk.vtkActor] = []
        self.crystal_hbond_visible = False
        self.crystal_short_contact_visible = False
        self.crystal_halogen_visible = False
        self.crystal_pi_visible = False
        self.crystal_ch_pi_visible = False
        self.crystal_custom_contact_visible = False; self.crystal_custom_contacts: list[dict] = []
        self.crystal_highlight_contact_visible = False; self.crystal_highlight_contacts: list[dict] = []
        self.crystal_ellipsoid_visible = False; self.crystal_ellipsoid_probability = 50; self.crystal_ellipsoid_style = "solid"
        self.crystal_miller_plane: Optional[tuple[int, int, int]] = None
        self.crystal_void_visible = False
        self.crystal_void_probe_radius, self.crystal_void_grid = 1.2, 28
        self.crystal_void_threshold, self.crystal_void_surface_style = 0.0, "surface"
        self.crystal_polyhedra_enabled = False
        self.crystal_polyhedra_center_elements, self.crystal_polyhedra_ligand_elements = "*", "*"
        self.crystal_polyhedra_min_distance, self.crystal_polyhedra_max_distance = 1.4, 3.1
        self.crystal_morphology_visible, self.crystal_morphology_max_index = False, 3
        self._init_crystal_overlay_cache(); self._crystal_overlay_refresh_timer = QtCore.QTimer(self); self._crystal_overlay_refresh_timer.setSingleShot(True); self._crystal_overlay_refresh_timer.timeout.connect(self._flush_deferred_crystal_overlay_refresh)
        self._crystal_overlay_slice_timer = QtCore.QTimer(self); self._crystal_overlay_slice_timer.setSingleShot(True); self._crystal_overlay_slice_timer.timeout.connect(self._process_next_crystal_overlay_slice)
        self.selection_actors: List[vtk.vtkActor] = []
        self.label_items: List[LabelItem] = []
        self._label_export_scale = 1.0
        self._suppress_labels_for_export = False
        self.mo_actors: List[vtk.vtkActor] = []
        self.force_arrow_actor: Optional[vtk.vtkActor] = None
        self.dipole_arrow_actor: Optional[vtk.vtkActor] = None
        self.dipole_vector: Optional[np.ndarray] = None
        self.dipole_arrow_visible = False
        self.force_vectors: Optional[np.ndarray] = None
        self.force_arrows_visible = False
        self.arrow_scale_mode = "normalized"
        self.arrow_absolute_scale = 1.0
        self.arrow_max_length = 5.0
        # Glyph arrows scale the whole arrow geometry by vector length.
        # These caps prevent very long absolute-scaled arrows from becoming
        # visually too thick.
        self.arrow_max_shaft_radius = 0.060
        self.arrow_max_tip_radius = 0.180
        self.selected_atoms: List[int] = []
        self.secondary_selected_atoms: List[int] = []

        self._selection_drag_mode: Optional[str] = None
        self._selection_drag_start: Optional[tuple[int, int]] = None
        self._selection_additive = False
        self._lasso_points: List[tuple[int, int]] = []
        self._selection_overlay_actor: Optional[vtk.vtkActor2D] = None
        self._selection_overlay_polydata: Optional[vtk.vtkPolyData] = None
        self._transform_drag_mode: Optional[str] = None
        self._transform_start_pos: Optional[tuple[int, int]] = None
        self._transform_initial_positions: Optional[np.ndarray] = None
        self._transform_indices: List[int] = []
        self._transform_centroid: Optional[np.ndarray] = None
        self._transform_origin: Optional[np.ndarray] = None
        self._transform_depth_z: float = 0.5
        self._transform_view_up: Optional[np.ndarray] = None
        self._transform_view_right: Optional[np.ndarray] = None
        self._menu_interaction_reset_pending = False
        self._ignore_next_vtk_mouse_move = False

        self.axes = axes_actor_class()
        self.orientation_widget = orientation_marker_class()
        self.orientation_widget.SetOrientationMarker(self.axes)
        self.orientation_widget.SetInteractor(self.interactor)
        self.orientation_widget.SetViewport(0.0, 0.0, 0.17, 0.17)
        self.orientation_widget.EnabledOn()
        self.orientation_widget.InteractiveOff()
        self.axes_visible = True
        self._scene_radius = 1.0
        self._rendering_deps_loaded = False; startup_duration("molecule_view.state_and_overlays", _startup_stage); startup_duration("molecule_view.init_total", _startup_total)

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        """Catch Qt-level mouse gestures before VTK camera interaction."""
        if watched is self.vtk_widget and self._handle_crystal_figure_mouse_event(event):
            return True
        if watched is self.vtk_widget and isinstance(event, QtGui.QContextMenuEvent):
            # Right click on the 3D canvas is reserved for rotation.  Swallow
            # context-menu events generated by Qt/platform backends without
            # interfering with the underlying right-button press/release stream.
            event.accept()
            return True
        if watched is self.vtk_widget and isinstance(event, QtGui.QMouseEvent):
            pos = event.position() if hasattr(event, "position") else event.pos()
            qx = int(round(float(pos.x())))
            qy = int(round(float(pos.y())))
            x, y = self._qt_to_vtk_display(qx, qy)
            mods = event.modifiers()
            if event.type() == QtCore.QEvent.Type.MouseButtonPress and self._menu_interaction_reset_pending:
                # The click that closes a menu may not have been delivered to
                # VTK as a clean press.  Sync VTK to the actual press position
                # before any camera interaction can start.
                self._sync_vtk_interactor_event_position(x, y)
                self._menu_interaction_reset_pending = False
            if event.type() == QtCore.QEvent.Type.MouseMove and self._ignore_next_vtk_mouse_move:
                # Discard one unsafe mouse move that may contain the large delta
                # from a menu-closing click to the actual drag position.
                self._sync_vtk_interactor_event_position(x, y)
                self._ignore_next_vtk_mouse_move = False
                return True

            if event.type() == QtCore.QEvent.Type.MouseButtonDblClick:
                if event.button() == QtCore.Qt.MouseButton.LeftButton:
                    self._sync_vtk_interactor_event_position(x, y)
                    self._on_double_click_position(x, y)
                    return True

            if event.type() == QtCore.QEvent.Type.MouseButtonPress:
                if event.button() == QtCore.Qt.MouseButton.LeftButton:
                    has_alt = bool(mods & QtCore.Qt.KeyboardModifier.AltModifier)
                    has_ctrl = bool(mods & QtCore.Qt.KeyboardModifier.ControlModifier)
                    has_shift = bool(mods & QtCore.Qt.KeyboardModifier.ShiftModifier)
                    if has_alt and has_ctrl:
                        self._begin_lasso_selection(x, y, additive=True)
                        return True
                    if has_ctrl:
                        self._begin_rect_selection(x, y, additive=has_shift)
                        return True
                    if has_alt:
                        self._begin_lasso_selection(x, y, additive=False)
                        return True
                    if has_shift:
                        self._select_single_atom(x, y)
                        return True
                if event.button() == QtCore.Qt.MouseButton.MiddleButton and (mods & QtCore.Qt.KeyboardModifier.AltModifier):
                    return bool(self._begin_selected_atom_transform("translate", x, y))
                if event.button() == QtCore.Qt.MouseButton.RightButton and (mods & QtCore.Qt.KeyboardModifier.AltModifier):
                    return bool(self._begin_selected_atom_transform("rotate", x, y))

            if event.type() == QtCore.QEvent.Type.MouseMove:
                if self._selection_drag_mode == "rect":
                    self._update_rect_selection_overlay(x, y)
                    return True
                if self._selection_drag_mode == "lasso":
                    self._update_lasso_selection_overlay(x, y)
                    return True
                if self._transform_drag_mode is not None:
                    self._update_selected_atom_transform(x, y)
                    return True

            if event.type() == QtCore.QEvent.Type.MouseButtonRelease:
                if self._selection_drag_mode == "rect" and event.button() == QtCore.Qt.MouseButton.LeftButton:
                    self._finish_rect_selection(x, y)
                    return True
                if self._selection_drag_mode == "lasso" and event.button() == QtCore.Qt.MouseButton.LeftButton:
                    self._finish_lasso_selection()
                    return True
                if self._transform_drag_mode == "translate" and event.button() == QtCore.Qt.MouseButton.MiddleButton:
                    self._finish_selected_atom_transform()
                    return True
                if self._transform_drag_mode == "rotate" and event.button() == QtCore.Qt.MouseButton.RightButton:
                    self._finish_selected_atom_transform()
                    return True

        return super().eventFilter(watched, event)

    def _sync_vtk_interactor_event_position(self, x: int, y: int) -> None:
        """Synchronize VTK event and last-event positions to the current Qt mouse position."""
        try:
            if self.interactor is None:
                return
            if hasattr(self.interactor, "SetEventPosition"):
                self.interactor.SetEventPosition(int(x), int(y))
            if hasattr(self.interactor, "SetLastEventPosition"):
                self.interactor.SetLastEventPosition(int(x), int(y))
        except Exception:
            pass

    def reset_interaction_state(self, *, after_menu: bool = False) -> None:
        """Cancel stale VTK/Qt drag state after menu activation or focus changes."""
        try:
            if self.style is not None and hasattr(self.style, "reset_interaction_state"):
                self.style.reset_interaction_state(
                    force_button_up=True,
                    ignore_next_mouse_move=bool(after_menu),
                )
        except TypeError:
            try:
                self.style.reset_interaction_state()
            except Exception:
                pass
        except Exception:
            pass

        self._selection_drag_mode = None
        self._selection_drag_start = None
        self._selection_additive = False
        self._lasso_points = []
        try:
            if self._selection_overlay_actor is not None:
                self._clear_selection_overlay()
        except Exception:
            pass

        self._transform_drag_mode = None
        self._transform_start_pos = None
        self._transform_initial_positions = None
        self._transform_indices = []
        self._transform_centroid = None
        self._transform_origin = None
        self._transform_view_up = None
        self._transform_view_right = None

        if after_menu:
            self._menu_interaction_reset_pending = True
            self._ignore_next_vtk_mouse_move = True

        try:
            if self.interactor is not None and hasattr(self.interactor, "SetLastEventPosition"):
                x, y = self.interactor.GetEventPosition()
                self.interactor.SetLastEventPosition(int(x), int(y))
        except Exception:
            pass

    def shutdown_vtk(self) -> None:
        """Release VTK/OpenGL resources before Qt destroys native windows.

        On Windows, leaving vtkWin32OpenGLRenderWindow alive until after the Qt
        native handle is destroyed can produce wglMakeCurrent errors during
        application shutdown.  This method is intentionally idempotent because
        it can be called from MainWindow, dialog close events, and widget close
        events.
        """
        if self._vtk_is_shutting_down:
            return
        self._vtk_is_shutting_down = True

        try:
            self._static_quality_timer.stop()
        except Exception:
            pass

        try:
            self._view_center_flush_timer.stop()
        except Exception:
            pass

        try:
            self.renderer.RemoveObserver(self._start_event_observer_id)
        except Exception:
            pass

        try:
            self.vtk_widget.removeEventFilter(self)
        except Exception:
            pass

        try:
            self.orientation_widget.EnabledOff()
            self.orientation_widget.SetInteractor(None)
        except Exception:
            pass

        try:
            self._remove_actors(self.selection_actors)
            self.selection_actors.clear()
            self._remove_actors(self.bond_actors)
            self.bond_actors.clear()
            self._remove_actors([item.actor for item in self.label_items])
            self.label_items.clear()
            self._remove_actors(self.mo_actors)
            self.mo_actors.clear()
            self._remove_actors(self._figure_atom_actors)
            self._figure_atom_actors.clear()
            self._remove_actors([
                self.atom_actor,
                self.atom_outline_actor,
                self.force_arrow_actor,
                self.dipole_arrow_actor,
            ])
        except Exception:
            pass

        self.actor_registry.reset_tracking()
        self.scene_layers.clear_all()

        try:
            if self.interactor is not None:
                self.interactor.SetInteractorStyle(None)
                self.interactor.RemoveAllObservers()
        except Exception:
            pass

        try:
            if self.render_window is not None and self.renderer is not None:
                self.render_window.RemoveRenderer(self.renderer)
        except Exception:
            pass

        try:
            if self.render_window is not None:
                self.render_window.Finalize()
        except Exception:
            pass

        try:
            if hasattr(self.vtk_widget, "Finalize"):
                self.vtk_widget.Finalize()
        except Exception:
            pass

        try:
            if self.interactor is not None and hasattr(self.interactor, "TerminateApp"):
                self.interactor.TerminateApp()
        except Exception:
            pass

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self.shutdown_vtk()
        super().closeEvent(event)

    def initialize(self) -> None:
        if self._vtk_is_shutting_down:
            return
        if os.environ.get("MOLEVIA_DISABLE_VTK_RENDER") == "1":
            return
        if os.environ.get("QT_QPA_PLATFORM", "").strip().lower().startswith("offscreen"):
            return
        app = QtWidgets.QApplication.instance()
        if app is not None and app.platformName().strip().lower().startswith("offscreen"):
            return
        self.interactor.Initialize()
        self.interactor.Start()

    def begin_edit(self) -> None:
        if self.begin_edit_callback is not None:
            self.begin_edit_callback()

    def _qt_to_vtk_display(self, qx: int, qy: int) -> tuple[int, int]:
        height = max(1, int(self.vtk_widget.height()))
        return int(qx), int(height - 1 - qy)

    def _display_to_qt(self, x: float, y: float) -> tuple[float, float]:
        height = max(1, int(self.vtk_widget.height()))
        return float(x), float(height - 1 - y)

    def _ensure_selection_overlay(self) -> vtk.vtkActor2D:
        if self._selection_overlay_actor is not None:
            return self._selection_overlay_actor
        poly = vtk.vtkPolyData()
        points = vtk.vtkPoints()
        lines = vtk.vtkCellArray()
        poly.SetPoints(points)
        poly.SetLines(lines)
        mapper = vtk.vtkPolyDataMapper2D()
        mapper.SetInputData(poly)
        coord = vtk.vtkCoordinate()
        coord.SetCoordinateSystemToDisplay()
        mapper.SetTransformCoordinate(coord)
        actor = vtk.vtkActor2D()
        actor.SetMapper(mapper)
        actor.GetProperty().SetColor(0.0, 0.35, 1.0)
        actor.GetProperty().SetLineWidth(1.5)
        if hasattr(actor, "PickableOff"):
            actor.PickableOff()
        self._add_actor2d(actor, SceneLayer.OVERLAY)
        self._selection_overlay_actor = actor
        self._selection_overlay_polydata = poly
        return actor

    def _set_selection_overlay_polyline(self, pts: list[tuple[int, int]], closed: bool = False) -> None:
        actor = self._ensure_selection_overlay()
        if self._selection_overlay_polydata is None:
            return
        poly = self._selection_overlay_polydata
        if closed and len(pts) > 1:
            draw_pts = pts + [pts[0]]
        else:
            draw_pts = pts
        vtk_points = vtk.vtkPoints()
        cells = vtk.vtkCellArray()
        if len(draw_pts) >= 2:
            for x, y in draw_pts:
                vtk_points.InsertNextPoint(float(x), float(y), 0.0)
            for i in range(len(draw_pts) - 1):
                line = vtk.vtkLine()
                line.GetPointIds().SetId(0, i)
                line.GetPointIds().SetId(1, i + 1)
                cells.InsertNextCell(line)
        poly.SetPoints(vtk_points)
        poly.SetLines(cells)
        poly.Modified()
        actor.SetVisibility(True)
        self._render()

    def _clear_selection_overlay(self) -> None:
        if self._selection_overlay_actor is not None:
            self.actor_registry.remove_actor(self._selection_overlay_actor)
            self._selection_overlay_actor = None
            self._selection_overlay_polydata = None
        self._render()

    def _begin_rect_selection(self, x: int, y: int, additive: bool = False) -> None:
        self._selection_drag_mode = "rect"
        self._selection_drag_start = (int(x), int(y))
        self._selection_additive = bool(additive)
        self._update_rect_selection_overlay(x, y)

    def _update_rect_selection_overlay(self, x: int, y: int) -> None:
        if self._selection_drag_start is None:
            return
        x0, y0 = self._selection_drag_start
        pts = [(x0, y0), (x, y0), (x, y), (x0, y)]
        self._set_selection_overlay_polyline(pts, closed=True)

    def _finish_rect_selection(self, x: int, y: int) -> None:
        if self._selection_drag_start is None:
            return
        x0, y0 = self._selection_drag_start
        xmin, xmax = sorted((x0, int(x)))
        ymin, ymax = sorted((y0, int(y)))
        self._select_atoms_by_screen_predicate(
            lambda xy: (xy[:, 0] >= xmin) & (xy[:, 0] <= xmax) & (xy[:, 1] >= ymin) & (xy[:, 1] <= ymax),
            additive=self._selection_additive,
        )
        self._selection_drag_mode = None
        self._selection_drag_start = None
        self._selection_additive = False
        self._clear_selection_overlay()

    def _begin_lasso_selection(self, x: int, y: int, additive: bool = False) -> None:
        self._selection_drag_mode = "lasso"
        self._selection_additive = bool(additive)
        self._lasso_points = [(int(x), int(y))]
        self._set_selection_overlay_polyline(self._lasso_points, closed=False)

    def _update_lasso_selection_overlay(self, x: int, y: int) -> None:
        p = (int(x), int(y))
        if not self._lasso_points or np.hypot(p[0] - self._lasso_points[-1][0], p[1] - self._lasso_points[-1][1]) >= 2.0:
            self._lasso_points.append(p)
        self._set_selection_overlay_polyline(self._lasso_points, closed=False)

    def _finish_lasso_selection(self) -> None:
        pts = list(self._lasso_points)
        if len(pts) >= 3:
            polygon = np.asarray(pts, dtype=np.float64)
            def predicate(xy: np.ndarray) -> np.ndarray:
                x = xy[:, 0]
                y = xy[:, 1]
                inside = np.zeros(x.shape, dtype=bool)
                xj, yj = polygon[-1]
                for xi, yi in polygon:
                    intersects = ((yi > y) != (yj > y)) & (x < (xj - xi) * (y - yi) / ((yj - yi) + 1.0e-12) + xi)
                    inside ^= intersects
                    xj, yj = xi, yi
                return inside
            self._select_atoms_by_screen_predicate(predicate, additive=self._selection_additive)
        self._selection_drag_mode = None
        self._selection_additive = False
        self._lasso_points = []
        self._clear_selection_overlay()

    def _select_atoms_by_screen_predicate(self, predicate, additive: bool = False) -> None:  # noqa: ANN001
        if self.molecule is None or not self.molecule.atoms:
            return
        positions = molecule_positions(self.molecule, dtype=np.float64)
        screen_xy, ndc_z = self._project_points_to_display(positions)
        finite = np.isfinite(screen_xy).all(axis=1) & np.isfinite(ndc_z) & (ndc_z >= -1.0) & (ndc_z <= 1.0)
        selected_mask = finite & predicate(screen_xy)
        new_indices = [int(i) for i in np.flatnonzero(selected_mask)]
        if additive:
            merged = list(self.selected_atoms)
            seen = set(merged)
            for idx in new_indices:
                if idx not in seen:
                    merged.append(idx)
                    seen.add(idx)
            self.selected_atoms = [idx for idx in merged if 0 <= idx < len(self.molecule.atoms)]
        else:
            self.selected_atoms = new_indices
        self._remove_actors(self.selection_actors)
        self.selection_actors.clear()
        self._build_selection_highlights()
        self._render()
        self.selection_changed.emit()

    @staticmethod
    def _selection_transform_center(positions: np.ndarray, indices: Sequence[int]) -> np.ndarray:
        """Return the pivot used for interactive selected-atom transforms.

        The live Alt-drag transform must be local to the selected atoms.  Keep
        this calculation independent of actor bounds, camera focal point, and
        whole-molecule center so a selected fragment rotates around its own
        centroid even when the molecule is far from the current view center.
        """
        if positions.size == 0:
            return np.zeros(3, dtype=np.float64)
        valid: list[int] = []
        for raw in indices:
            try:
                idx = int(raw)
            except Exception:
                continue
            if 0 <= idx < len(positions):
                valid.append(idx)
        if not valid:
            return np.zeros(3, dtype=np.float64)
        selected_positions = np.asarray(positions[valid], dtype=np.float64)
        return np.mean(selected_positions, axis=0)

    def _begin_selected_atom_transform(self, mode: str, x: int, y: int) -> bool:
        if self.molecule is None or not self.selected_atoms:
            return False
        indices = [i for i in self.selected_atoms if 0 <= i < len(self.molecule.atoms)]
        if not indices:
            return False

        # Alt+right-drag is a geometry edit, not a camera operation.  Reset any
        # stale VTK button state before starting so the trackball camera cannot
        # also rotate around its focal point, which is normally the whole
        # molecule center.
        self.reset_interaction_state(after_menu=False)
        self._sync_vtk_interactor_event_position(x, y)

        self.begin_edit()
        positions = molecule_positions(self.molecule, dtype=np.float64)
        origin = self._selection_transform_center(positions, indices)
        self._transform_drag_mode = mode
        self._transform_start_pos = (int(x), int(y))
        self._transform_indices = indices
        self._transform_initial_positions = positions[indices].copy()
        self._transform_centroid = origin
        self._transform_origin = origin.copy()
        _, _, z = self._world_to_display(origin)
        self._transform_depth_z = float(max(0.0, min(1.0, z)))
        camera = self.renderer.GetActiveCamera()
        self._transform_view_up = unit_vector(np.asarray(camera.GetViewUp(), dtype=np.float64))
        self._transform_view_right = self._camera_right_vector()
        return True

    def _update_selected_atom_transform(self, x: int, y: int) -> None:
        if (
            self.molecule is None
            or self._transform_drag_mode is None
            or self._transform_start_pos is None
            or self._transform_initial_positions is None
            or self._transform_origin is None
        ):
            return
        x0, y0 = self._transform_start_pos
        indices = self._transform_indices
        if self._transform_drag_mode == "translate":
            p0 = self._display_to_world(x0, y0, self._transform_depth_z)
            p1 = self._display_to_world(int(x), int(y), self._transform_depth_z)
            delta = p1 - p0
            new_positions = self._transform_initial_positions + delta[None, :]
        else:
            dx = float(x - x0)
            dy = float(y - y0)
            up = self._transform_view_up if self._transform_view_up is not None else np.array([0.0, 1.0, 0.0])
            right = self._transform_view_right if self._transform_view_right is not None else np.array([1.0, 0.0, 0.0])
            yaw = dx * 0.012
            # ``x`` and ``y`` are VTK display coordinates.  Qt mouse Y grows
            # downward, but VTK display Y grows upward after _qt_to_vtk_display()
            # converts the event position.  Invert the vertical delta so an
            # actual upward/downward mouse drag produces the same intuitive
            # pitch direction as the on-screen object manipulation.
            pitch = -dy * 0.012
            origin = self._transform_origin
            rel = self._transform_initial_positions - origin[None, :]
            rotated = np.asarray([rodrigues_rotate(rodrigues_rotate(v, up, yaw), right, pitch) for v in rel], dtype=np.float64)
            new_positions = origin[None, :] + rotated
        for idx, p in zip(indices, new_positions):
            self.molecule.atoms[idx].set_pos(p)
        mark_molecule_geometry_changed(self.molecule)
        self.preview_geometry_after_edit()

    def _finish_selected_atom_transform(self) -> None:
        if self.molecule is not None and self._transform_drag_mode is not None:
            self.molecule.modified = True
            if not self.refresh_geometry_only(render=True, source="selected_atom_transform_finish"):
                self.refresh_scene(reset_camera=False)
            self.selection_changed.emit()
            self.molecule_modified.emit()
        self._transform_drag_mode = None
        self._transform_start_pos = None
        self._transform_initial_positions = None
        self._transform_indices = []
        self._transform_centroid = None
        self._transform_origin = None
        self._transform_view_up = None
        self._transform_view_right = None

    def _handle_double_click_clear(self, x: int, y: int) -> bool:
        if not self.selection_interaction_enabled:
            return False
        if not self.allow_double_click_clear_selection:
            return False
        if self.molecule is None:
            return False
        idx = self._pick_atom_by_ray(x, y, strict=True)
        if idx < 0 or self.double_click_clear_anywhere:
            self.clear_selection()
            return True
        return False

    def _add_actor(self, actor: object | None, layer: SceneLayer | None = None) -> None:
        self.actor_registry.add_actor(actor, layer=layer)

    def _add_actor2d(self, actor: object | None, layer: SceneLayer | None = None) -> None:
        self.actor_registry.add_actor(actor, layer=layer, two_dimensional=True)

    def _remove_actors(self, actors: Iterable[vtk.vtkProp]) -> None:
        self.actor_registry.remove_many(actors)

    def _current_scene_spec(self):
        return molecule_scene_spec_from_state(
            molecule=self.molecule, display_mode=self.display_mode, color_mode=self.color_mode,
            style_mode=self.style_mode, bond_order_display_mode=self.bond_order_display_mode,
            atom_label_mode=self.atom_label_mode, outline_emphasis_enabled=self.outline_emphasis_enabled,
        )

    def _sync_scene_layers(self) -> None:
        self._scene_spec = self._current_scene_spec()
        sync_bundle_to_layers(self._current_actor_bundle(), self.scene_layers)
        self._sync_crystal_atom_visibility()

    def _emit_selection_changed_with_reason(self, reason: str = "selection", *, previous_selection_count: int = 0) -> None:
        """Emit selection_changed with temporary synchronous context."""
        self._selection_changed_reason = str(reason or "selection")
        self._selection_changed_previous_count = int(previous_selection_count or 0)
        try:
            self.selection_changed.emit()
        finally:
            self._selection_changed_reason = ""
            self._selection_changed_previous_count = 0

    @perf_traced_method("gui.molecule_view.set_molecule")
    def set_molecule(self, mol: Optional[Molecule], reset_camera: bool = True, *, camera_state: object = None, view_center: Sequence[float] | None = None) -> None:
        _startup_started = startup_timer(); atom_count, bond_count = (len(getattr(mol, "atoms", []) or []), len(getattr(mol, "bonds", []) or [])) if mol is not None else (0, 0)
        if getattr(self, "molecule", None) is not mol: self.clear_structure_specific_vector_overlays(render=False)
        geometry_switch_decision = self._geometry_only_switch_decision_for_molecule(mol, atom_count=atom_count, bond_count=bond_count)
        with perf_span("gui.molecule_view.set_molecule.assign_molecule", atom_count=atom_count, bond_count=bond_count):
            self.molecule = mol
        previous_selection_count = len(self.selected_atoms)
        with perf_span("gui.molecule_view.set_molecule.clear_selection", previous_selection_count=previous_selection_count):
            self.selected_atoms.clear()
        with perf_span("gui.molecule_view.set_molecule.set_camera_projection_mode"):
            self.set_camera_projection_mode(_camera_projection_for_molecule(mol), render=False)
        if not reset_camera:
            if camera_state is not None:
                with perf_span("gui.molecule_view.set_molecule.apply_camera_state"):
                    try:
                        apply_camera_state(self.renderer.GetActiveCamera(), camera_state)
                    except Exception: pass
            if view_center is not None:
                with perf_span("gui.molecule_view.set_molecule.move_camera_focal_point"):
                    self._move_camera_focal_point(view_center, render=False)
        geometry_only_applied = False
        if geometry_switch_decision.allowed:
            geometry_only_applied = self._try_geometry_only_molecule_switch(
                reset_camera=reset_camera,
                atom_count=atom_count,
                bond_count=bond_count,
            )
        if not geometry_only_applied:
            with perf_span("gui.molecule_view.set_molecule.refresh_scene_call", reset_camera=reset_camera, atom_count=atom_count, bond_count=bond_count):
                self.refresh_scene(reset_camera=reset_camera)
        selection_reason = "molecule_switch_empty_selection" if previous_selection_count == 0 else "molecule_switch_cleared_selection"
        with perf_span("gui.molecule_view.set_molecule.selection_changed_emit", selection_count=len(self.selected_atoms), reason=selection_reason, previous_selection_count=previous_selection_count):
            self._emit_selection_changed_with_reason(selection_reason, previous_selection_count=previous_selection_count); startup_duration("molecule_view.set_molecule", _startup_started, atom_count=atom_count, bond_count=bond_count, reset_camera=bool(reset_camera), geometry_only=bool(geometry_only_applied))

    def set_camera_projection_mode(self, mode: str, *, render: bool = True) -> None:
        if mode not in CAMERA_PROJECTION_MODES:
            mode = DEFAULT_MOLECULE_CAMERA_PROJECTION
        camera = self.renderer.GetActiveCamera()
        if camera is None:
            self.camera_projection_mode = mode
            return
        target_parallel = mode == "Orthographic"
        current_parallel = bool(camera.GetParallelProjection())
        if self.camera_projection_mode == mode and current_parallel == target_parallel:
            perf_event("gui.molecule_view.set_camera_projection_mode_noop", mode=mode, render=render)
            return
        self.camera_projection_mode = mode
        if target_parallel:
            camera.ParallelProjectionOn()
        else:
            camera.ParallelProjectionOff()
        self._update_zoom_limits()
        self.renderer.ResetCameraClippingRange()
        if render:
            self._render()

    def set_default_camera_projection_for_molecule(self, mol: Optional[Molecule], *, render: bool = False) -> None:
        self.set_camera_projection_mode(_camera_projection_default_for_molecule(mol), render=render)

    def set_mo_mode(self, mode: str) -> None:
        self.mo_mode = mode
        self.refresh_mo_display()

    def set_axes_visible(self, visible: bool) -> None:
        self.axes_visible = bool(visible)
        if self.axes_visible:
            self.orientation_widget.EnabledOn()
        else:
            self.orientation_widget.EnabledOff()
        self._render()

    def _molecule_weighted_center(self) -> Optional[np.ndarray]:
        if self.molecule is None or not self.molecule.atoms:
            return None
        if self.crystal_figure_presentation is not None:
            visible = self.crystal_figure_presentation.visible
            return np.mean([self.molecule.atoms[index].pos() for index in visible], axis=0) if visible else None
        stats = get_molecule_geometry_stats(self.molecule)
        return np.asarray(stats.weighted_center_for(f"view_radius:{self.display_mode}", lambda symbol: _atom_radius(symbol, self.display_mode)))

    def _move_camera_focal_point(self, center: Sequence[float], *, render: bool = False) -> None:
        """Move the camera focal point while preserving direction and zoom."""
        if center is None:
            return
        c = np.asarray(center, dtype=np.float64)
        if c.shape[0] < 3 or not np.all(np.isfinite(c[:3])):
            return
        camera = self.renderer.GetActiveCamera()
        old_focal = np.asarray(camera.GetFocalPoint(), dtype=np.float64)
        old_pos = np.asarray(camera.GetPosition(), dtype=np.float64)
        view_offset = old_pos - old_focal
        if float(np.linalg.norm(view_offset)) < 1.0e-9:
            view_offset = np.asarray([0.0, 0.0, max(8.0, self._scene_radius * 3.0)], dtype=np.float64)
        camera.SetFocalPoint(float(c[0]), float(c[1]), float(c[2]))
        camera.SetPosition(float(c[0] + view_offset[0]), float(c[1] + view_offset[1]), float(c[2] + view_offset[2]))
        self.renderer.ResetCameraClippingRange()
        self._update_zoom_limits()
        if render:
            self._render()

    def camera_state(self) -> Optional[dict[str, object]]:
        return capture_camera_state(self.renderer.GetActiveCamera())

    def restore_camera_state(self, state: object, *, render: bool = True) -> bool:
        camera = self.renderer.GetActiveCamera()
        if not apply_camera_state(camera, state):
            return False
        self.renderer.ResetCameraClippingRange()
        self._update_zoom_limits()
        if render:
            self._render()
        return True

    def set_view_center(self, center: Sequence[float], *, render: bool = True) -> None:
        """Set the current line-of-sight center to an explicit world coordinate."""
        self._move_camera_focal_point(center, render=render)

    def _focus_camera_on_molecule_center(self) -> None:
        """Set the camera focal point to the displayed molecule center.

        VTK ResetCamera can be influenced by actor bounds and may leave the
        camera looking at the world origin in some scenes.  After a reset, keep
        the newly computed view distance/direction but move the focal point to
        the molecule center.
        """
        center = self._molecule_weighted_center()
        if center is None:
            return
        self._move_camera_focal_point(center, render=False)

    def center_on_molecule(self) -> None:
        """Move the current view center to the molecule center without resetting zoom."""
        if self.molecule is None or not self.molecule.atoms:
            return
        center = self._molecule_weighted_center()
        if center is None:
            return
        self._move_camera_focal_point(center, render=True)

    def view_is_centered_on_molecule(self, *, tolerance_factor: float = 0.06, min_tolerance: float = 0.08) -> bool:
        """Return True when the camera focal point still tracks the molecule center.

        Structure-builder edits should keep newly extended molecules centered by
        default, but they must not undo a deliberate user pan/translation.  This
        method treats the view as user-shifted when the current focal point is
        measurably away from the molecule center before the edit starts.
        """
        if self.molecule is None or not self.molecule.atoms:
            return False
        center = self._molecule_weighted_center()
        current = self.current_view_center()
        if center is None or current is None:
            return False
        delta = float(np.linalg.norm(np.asarray(current, dtype=np.float64)[:3] - center[:3]))
        tolerance = max(float(min_tolerance), float(self._scene_radius) * float(tolerance_factor))
        return bool(delta <= tolerance)

    def set_rotation_sensitivity(self, value: float) -> None:
        self.style.set_rotation_sensitivity(value)

    def set_mo_opacity(self, opacity: float) -> None:
        self.mo_opacity = opacity
        for actor in self.mo_actors:
            actor.GetProperty().SetOpacity(opacity)
        self._render()

    def set_mo_isovalue(self, iso: float) -> None:
        self.mo_isovalue = max(0.0, iso)
        self.refresh_mo_display()

    @perf_traced_method("gui.molecule_view.ensure_rendering_dependencies_loaded")
    def _ensure_rendering_dependencies_loaded(self) -> None:
        if self._rendering_deps_loaded:
            return
        _startup_started = startup_timer(); app = QtWidgets.QApplication.instance()
        status = None
        if isinstance(self.window(), QtWidgets.QMainWindow):
            status = self.window().statusBar()
            status.showMessage("初回レンダリング依存を読み込み中...", 0)
        if app is not None:
            app.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            _rendering_atoms_module()
            _rendering_bonds_module()
            _rendering_orbitals_module()
            _rendering_styles_module()
            _numpy_support_module()
            self._rendering_deps_loaded = True
        finally:
            if app is not None:
                app.restoreOverrideCursor()
            startup_duration("molecule_view.rendering_dependencies", _startup_started); status is not None and status.showMessage("レンダリング依存の読み込みが完了しました", 1200)

    @perf_traced_method("gui.molecule_view.refresh_scene")
    def refresh_scene(self, reset_camera: bool = False) -> None:
        _startup_started = startup_timer()
        from molecule_editor.gui.molecule_view_first_visual import clear_saved_analysis_view
        clear_saved_analysis_view(self)
        self._remove_actors(self._figure_atom_actors)
        self._figure_atom_actors.clear()
        self._figure_atom_sources.clear()
        self._figure_atom_outlines.clear()
        self.crystal_figure_presentation = figure_presentation(self.molecule)
        if self.atom_actor is not None:
            self.actor_registry.remove_actor(self.atom_actor)
            self.atom_actor = None
        if self.atom_outline_actor is not None:
            self.actor_registry.remove_actor(self.atom_outline_actor)
            self.atom_outline_actor = None
        self.atom_polydata = None
        self.atom_glyph_source = None
        self.bond_geometry_polydata = None; self.bond_geometry_n_lines = 0
        if self.force_arrow_actor is not None:
            self.actor_registry.remove_actor(self.force_arrow_actor)
            self.force_arrow_actor = None
        if self.dipole_arrow_actor is not None:
            self.actor_registry.remove_actor(self.dipole_arrow_actor)
            self.dipole_arrow_actor = None
        if self.crystal_cell_actor is not None:
            self.actor_registry.remove_actor(self.crystal_cell_actor)
            self.crystal_cell_actor = None
        self._remove_actors(self.crystal_overlay_actors)
        self.crystal_overlay_actors.clear()
        if hasattr(self, "_clear_crystal_overlay_actor_cache"): self._clear_crystal_overlay_actor_cache(clear_global=False)
        self._remove_actors(self.bond_actors)
        self._remove_actors(self.interactive_bond_actors)
        self._remove_actors(self.selection_actors)
        self._remove_actors([item.actor for item in self.label_items]); self._clear_crystal_measurement_annotations()
        self.bond_actors.clear()
        self.interactive_bond_actors.clear()
        self._interactive_bond_lod_enabled = False
        self.bond_outline_actors.clear()
        self.selection_actors.clear()
        self.label_items.clear()
        if self.molecule is None:
            self._large_scene_lod_policy = None; self._geometry_refresh_signature = None
            self.normalize_selection(emit=False)
            self._sync_scene_layers()
            self._render(); startup_duration("molecule_view.refresh_scene", _startup_started, atom_count=0, bond_count=0, reset_camera=bool(reset_camera))
            return

        self._ensure_rendering_dependencies_loaded()
        self.normalize_selection(emit=False)
        from molecule_editor.rendering.outlines import gpu_outlines_available
        self._large_scene_lod_policy = large_scene_lod_policy(
            self.molecule,
            display_mode=self.display_mode,
            bond_order_display_mode=self.bond_order_display_mode,
            outline_emphasis_enabled=self.outline_emphasis_enabled,
            gpu_outlines_available=self.outline_emphasis_enabled and gpu_outlines_available(self.render_window),
        )
        perf_event(
            "gui.molecule_view.large_scene_lod_policy",
            **self._large_scene_lod_policy.metadata(),
            display_mode=self.display_mode,
            color_mode=self.color_mode,
            style_mode=self.style_mode,
            requested_bond_order_display_mode=self.bond_order_display_mode,
            requested_outline_emphasis_enabled=self.outline_emphasis_enabled,
        )
        self._atom_glyph_high_quality = (
            bool(self._large_scene_lod_policy.atom_high_quality)
            if self._large_scene_lod_policy.enabled
            else not self._force_interactive_atom_quality
        )
        self._static_quality_timer.stop()
        from molecule_editor.gui.molecule_view_first_visual import build_scene_with_first_visual_staging

        build_scene_with_first_visual_staging(self, reset_camera=reset_camera)
        startup_duration("molecule_view.refresh_scene", _startup_started, atom_count=len(getattr(self.molecule, "atoms", []) or []), bond_count=len(getattr(self.molecule, "bonds", []) or []), reset_camera=bool(reset_camera))

    def _set_atom_glyph_resolution(self, high_quality: bool, render: bool = True) -> None:
        requested_high_quality = bool(high_quality)
        if self.crystal_figure_presentation is not None:
            for source, molecule in self._figure_atom_sources:
                theta, phi = _glyph_resolution_for_molecule(molecule, high_quality)
                source.SetThetaResolution(theta)
                source.SetPhiResolution(phi)
                source.Modified()
            if render:
                self._render()
            return
        policy = getattr(self, "_large_scene_lod_policy", None)
        if policy is not None and policy.enabled:
            high_quality = False
            if requested_high_quality:
                perf_event(
                    "gui.molecule_view.large_scene_lod_static_restore_suppressed",
                    **policy.metadata(),
                )
        if self.molecule is None:
            self._atom_glyph_high_quality = high_quality
            return
        if self._atom_glyph_high_quality == high_quality and self.atom_glyph_source is not None:
            return
        self._atom_glyph_high_quality = high_quality
        if self.atom_glyph_source is None:
            return
        theta_resolution, phi_resolution = _glyph_resolution_for_molecule(self.molecule, high_quality)
        self.atom_glyph_source.SetThetaResolution(theta_resolution)
        self.atom_glyph_source.SetPhiResolution(phi_resolution)
        self.atom_glyph_source.Modified()
        if render:
            self._render()

    def _set_outline_actors_visible(self, visible: bool, render: bool = False) -> None:
        """Only separate CPU silhouettes need hiding during a drag."""
        policy = getattr(self, "_large_scene_lod_policy", None)
        actual_visible = bool(
            visible
            and self.outline_emphasis_enabled
            and not (policy is not None and policy.enabled and not policy.outline_emphasis_enabled)
        )
        self._sync_crystal_outline_visibility(actual_visible)
        for actor in self._figure_atom_outlines:
            actor.SetVisibility(actual_visible)
        for actor in list(self.bond_outline_actors):
            if actor is not None:
                actor.SetVisibility(actual_visible)
        if render:
            self._render()

    def _update_zoom_limits(self) -> None:
        if self.molecule is None or not self.molecule.atoms:
            radius = 1.0
        else:
            stats = get_molecule_geometry_stats(self.molecule)
            radius = stats.scene_radius_for(f"view_radius:{self.display_mode}", lambda symbol: _atom_radius(symbol, self.display_mode))
        self._scene_radius = radius
        self.style.set_zoom_limits(
            min_distance=radius * MIN_CAMERA_DISTANCE_FACTOR,
            max_distance=radius * MAX_CAMERA_DISTANCE_FACTOR,
            min_parallel_scale=radius * MIN_PARALLEL_SCALE_FACTOR,
            max_parallel_scale=radius * MAX_PARALLEL_SCALE_FACTOR,
        )

    @perf_traced_method("gui.molecule_view.build_atoms")
    def _build_atoms(self) -> None:
        if self.molecule is None:
            return
        if self.crystal_figure_presentation is not None:
            from molecule_editor.gui.molecule_view_figure import build_figure_atoms

            build_figure_atoms(self)
            return
        policy = getattr(self, "_large_scene_lod_policy", None)
        perf_event(
            "gui.molecule_view.build_atoms_policy",
            large_scene_lod_enabled=bool(policy is not None and policy.enabled),
            atom_high_quality=bool(self._atom_glyph_high_quality),
            atom_count=len(self.molecule.atoms),
            bond_count=len(self.molecule.bonds),
        )
        outline = self.outline_emphasis_enabled and (policy is None or policy.outline_emphasis_enabled)
        actor, poly, source = _make_atom_glyph_actor(
            self.molecule,
            self.display_mode,
            self.color_mode,
            self.style_mode,
            self._atom_glyph_high_quality,
            outline=outline,
        )
        self.atom_actor = actor
        actor.SetVisibility(not self._crystal_ellipsoid_replaces_atom_spheres())
        self.atom_polydata = poly
        self.atom_glyph_source = source

        self._add_actor(actor, SceneLayer.MOLECULE)

        if outline and source is not None and not (policy is not None and policy.enabled):
            outline_actor = _make_atom_polydata_silhouette_actor(
                poly,
                source,
                self.display_mode,
                self.renderer.GetActiveCamera(),
                line_width=2.1 if self.style_mode == "Matte" else 2.4,
            )
            if outline_actor is not None:
                self.atom_outline_actor = outline_actor
                outline_actor.SetVisibility(
                    not self._crystal_ellipsoid_replaces_atom_spheres()
                    and not self._outline_temporarily_hidden
                )
                self._add_actor(outline_actor, SceneLayer.MOLECULE)

    def normalize_selection(self, emit: bool = False) -> bool:
        old = list(self.selected_atoms)
        old_secondary = list(self.secondary_selected_atoms)

        def normalized(indices: Sequence[int], atom_count: int) -> List[int]:
            seen: set[int] = set()
            out: List[int] = []
            for raw_idx in indices:
                try:
                    idx = int(raw_idx)
                except Exception:
                    continue
                if 0 <= idx < atom_count and idx not in seen and (self.crystal_figure_presentation is None or idx in self.crystal_figure_presentation.visible):
                    out.append(idx)
                    seen.add(idx)
            return out
        if self.molecule is None:
            self.selected_atoms = []
            self.secondary_selected_atoms = []
        else:
            n = len(self.molecule.atoms)
            self.selected_atoms = normalized(old, n)
            self.secondary_selected_atoms = normalized(old_secondary, n)
        changed = self.selected_atoms != old or self.secondary_selected_atoms != old_secondary
        if changed and emit:
            self.selection_changed.emit()
        return changed

    @perf_traced_method("gui.molecule_view.build_selection_highlights")
    def _build_selection_highlights(self) -> None:
        """Cover semantic atom selections with translucent CPK overlays."""
        self.normalize_selection(emit=False)
        if self.molecule is None:
            return

        groups = (
            (self.selected_atoms, SELECTION_HIGHLIGHT_COLOR, float(SELECTION_HIGHLIGHT_OPACITY)),
            (self.secondary_selected_atoms, SECONDARY_SELECTION_HIGHLIGHT_COLOR, float(SECONDARY_SELECTION_HIGHLIGHT_OPACITY)),
        )
        for indices, color, opacity in groups:
            valid = [idx for idx in indices if 0 <= idx < len(self.molecule.atoms)]
            if not valid:
                continue

            positions = np.ascontiguousarray(
                np.asarray([self.molecule.atoms[idx].pos() for idx in valid], dtype=np.float32)
            )
            radii = np.asarray(
                [
                    _atom_radius(self.molecule.atoms[idx].symbol, self.display_mode)
                    * SELECTION_HIGHLIGHT_RADIUS_FACTOR
                    + SELECTION_HIGHLIGHT_RADIUS_PAD
                    for idx in valid
                ],
                dtype=np.float32,
            )
            scales = np.repeat(radii[:, None], 3, axis=1).astype(np.float32, copy=False)

            points = vtk.vtkPoints()
            points.SetData(_numpy_to_vtk(positions, deep=True))

            scale_array = _numpy_to_vtk(np.ascontiguousarray(scales), deep=True)
            scale_array.SetName("scale")
            scale_array.SetNumberOfComponents(3)

            n = int(positions.shape[0])
            verts_np = np.empty((n, 2), dtype=np.int64)
            if n > 0:
                verts_np[:, 0] = 1
                verts_np[:, 1] = np.arange(n, dtype=np.int64)
            verts = vtk.vtkCellArray()
            if n > 0:
                set_cell_array_from_legacy(verts, n, _numpy_to_vtk_id_type_array(verts_np.ravel(), deep=True))

            poly = vtk.vtkPolyData()
            poly.SetPoints(points)
            poly.SetVerts(verts)
            poly.GetPointData().AddArray(scale_array)

            sphere_source = vtk.vtkSphereSource()
            sphere_source.SetRadius(1.0)
            theta_resolution, phi_resolution = _glyph_resolution_for_molecule(
                self.molecule, self._atom_glyph_high_quality
            )
            sphere_source.SetThetaResolution(theta_resolution)
            sphere_source.SetPhiResolution(phi_resolution)

            mapper = vtk.vtkGlyph3DMapper()
            mapper.SetInputData(poly)
            mapper.SetSourceConnection(sphere_source.GetOutputPort())
            if hasattr(mapper, "OrientOff"):
                mapper.OrientOff()
            if hasattr(mapper, "ScalingOn"):
                mapper.ScalingOn()
            if hasattr(mapper, "SetScaleArray"):
                mapper.SetScaleArray("scale")
            if hasattr(mapper, "SetScaleModeToScaleByVectorComponents"):
                mapper.SetScaleModeToScaleByVectorComponents()
            elif hasattr(mapper, "SetScaleModeToScaleByComponents"):
                mapper.SetScaleModeToScaleByComponents()
            if hasattr(mapper, "SetScaleFactor"):
                mapper.SetScaleFactor(1.0)
            if hasattr(mapper, "ScalarVisibilityOff"):
                mapper.ScalarVisibilityOff()

            actor = vtk.vtkActor()
            actor.SetMapper(mapper)
            prop = actor.GetProperty()
            prop.SetColor(*color)
            prop.SetOpacity(opacity)
            prop.LightingOff()
            if hasattr(actor, "ForceTranslucentOn"):
                actor.ForceTranslucentOn()
            self._add_actor(actor, SceneLayer.SELECTION)
            self.selection_actors.append(actor)

    def _display_to_world(self, x: int, y: int, z: float) -> np.ndarray:
        self.renderer.SetDisplayPoint(float(x), float(y), float(z))
        self.renderer.DisplayToWorld()
        wx, wy, wz, ww = self.renderer.GetWorldPoint()
        if abs(ww) < 1e-12:
            return np.array([wx, wy, wz], dtype=np.float64)
        return np.array([wx / ww, wy / ww, wz / ww], dtype=np.float64)

    def _screen_pick_tolerance_world(self, positions: np.ndarray, ray_depths: np.ndarray) -> np.ndarray:
        height = max(1, int(self.render_window.GetSize()[1]))
        camera = self.renderer.GetActiveCamera()
        if camera.GetParallelProjection():
            world_per_pixel = (2.0 * float(camera.GetParallelScale())) / float(height)
            return np.full(positions.shape[0], RAY_PICK_MIN_SCREEN_PIXELS * world_per_pixel, dtype=np.float64)

        fov_rad = np.radians(float(camera.GetViewAngle()))
        safe_depths = np.maximum(ray_depths, 1.0e-6)
        world_per_pixel = (2.0 * safe_depths * np.tan(0.5 * fov_rad)) / float(height)
        return RAY_PICK_MIN_SCREEN_PIXELS * world_per_pixel

    def _pick_atom_by_ray(self, x: int, y: int, strict: bool = False) -> int:
        if self.molecule is None or not self.molecule.atoms:
            return -1
        p_near = self._display_to_world(x, y, 0.0)
        p_far = self._display_to_world(x, y, 1.0)
        camera = self.renderer.GetActiveCamera()

        if camera.GetParallelProjection():
            ray_origin = p_near
            ray_direction = unit_vector(p_far - p_near)
        else:
            ray_origin = np.asarray(camera.GetPosition(), dtype=np.float64)
            ray_direction = unit_vector(p_near - ray_origin)
            if float(np.linalg.norm(ray_direction)) < 1e-12:
                ray_direction = unit_vector(p_far - p_near)

        if float(np.linalg.norm(ray_direction)) < 1e-12:
            return -1

        positions = molecule_positions(self.molecule, dtype=np.float64)
        rel = positions - ray_origin[None, :]
        t_center = rel @ ray_direction
        closest = ray_origin[None, :] + t_center[:, None] * ray_direction[None, :]
        radial = positions - closest
        d2 = np.einsum("ij,ij->i", radial, radial)

        if self.crystal_figure_presentation is None:
            radii = np.asarray([_atom_radius(atom.symbol, self.display_mode) for atom in self.molecule.atoms], dtype=np.float64)
        else:
            from molecule_editor.gui.molecule_view_figure import instance_radius

            radii = np.asarray([instance_radius(self, index) for index in range(len(self.molecule.atoms))], dtype=np.float64)
        factor = RAY_PICK_RADIUS_FACTOR * (0.72 if strict else 1.0)
        hit_radius = radii * factor
        if not strict and self.display_mode in {"Line", "Ball-and-stick"}:
            hit_radius = np.maximum(hit_radius, self._screen_pick_tolerance_world(positions, t_center))

        discriminant = hit_radius * hit_radius - d2
        candidate = discriminant >= 0.0
        if self.crystal_figure_presentation is not None:
            visible = self.crystal_figure_presentation.visible
            candidate &= np.asarray([index in visible for index in range(len(positions))], dtype=bool)
        if not np.any(candidate):
            return -1

        half_chord = np.zeros_like(t_center)
        half_chord[candidate] = np.sqrt(discriminant[candidate])
        t_entry = t_center - half_chord
        t_exit = t_center + half_chord
        first_surface = np.where(t_entry > 0.0, t_entry, t_exit)
        hits = candidate & (first_surface > 0.0)
        if not np.any(hits):
            return -1

        hit_indices = np.flatnonzero(hits)
        rank = np.lexsort((d2[hit_indices], first_surface[hit_indices]))
        return int(hit_indices[int(rank[0])])

    def select_molecule_containing_atom(self, atom_index: int) -> bool:
        indices = self._component_indices_for_atom(atom_index)
        if not indices:
            return False
        self._set_selected_atoms(indices, emit=True)
        return True

    def _select_single_atom(self, x: int, y: int) -> None:
        """Select only the clicked atom; clear all other selections."""
        if self.molecule is None or self.atom_actor is None:
            return
        idx = self._pick_atom_by_ray(x, y)
        if idx < 0 or idx >= len(self.molecule.atoms):
            return
        self._set_selected_atoms([int(idx)], emit=True)

    def _on_pick_position(self, x: int, y: int) -> None:
        if not self.selection_interaction_enabled:
            return
        if self.molecule is None or self.atom_actor is None:
            return
        idx = self._pick_atom_by_ray(x, y)
        if idx < 0 or idx >= len(self.molecule.atoms):
            return
        if self.atom_click_edit_callback is not None:
            try:
                if self.atom_click_edit_callback(int(idx)):
                    return
            except Exception:
                # Fall back to normal selection if an external tool callback
                # fails unexpectedly.
                pass
        if idx in self.selected_atoms:
            self.selected_atoms.remove(idx)
        else:
            self.selected_atoms.append(idx)
            if len(self.selected_atoms) > len(self.molecule.atoms):
                self.selected_atoms = self.selected_atoms[-len(self.molecule.atoms):]
        self.refresh_selection(render=True, emit=True, source="pick_position")

    def _on_double_click_position(self, x: int, y: int) -> None:
        """Select the whole visible molecule on atom double-click; clear empty space."""
        if not self.selection_interaction_enabled or self.molecule is None:
            return
        idx = self._pick_atom_by_ray(x, y, strict=True)
        if 0 <= idx < len(self.molecule.atoms):
            if self.allow_double_click_component_selection:
                self.select_molecule_containing_atom(int(idx))
            return
        self._handle_double_click_clear(x, y)

    def clear_selection(self) -> None:
        self.selected_atoms.clear()
        self.refresh_selection(render=True, emit=True, source="clear_selection")

    def set_selected_bond_order(self, order: int) -> bool:
        if self.molecule is None or len(self.selected_atoms) < 2:
            return False
        self.begin_edit()
        i, j = self.selected_atoms[-2], self.selected_atoms[-1]
        if i == j:
            return False
        a, b = min(i, j), max(i, j)
        for bond in self.molecule.bonds:
            if (bond.i, bond.j) == (a, b):
                bond.order = normalize_bond_order(order)
                bond.provenance = "user_override"
                self.molecule.modified = True
                self.refresh_scene(reset_camera=False)
                self.molecule_modified.emit()
                return True
        self.molecule.bonds.append(Bond(a, b, normalize_bond_order(order), provenance="user_override"))
        self.molecule.modified = True
        self.refresh_scene(reset_camera=False)
        self.molecule_modified.emit()
        return True

    def preview_geometry_after_edit(self) -> None:
        """Refresh only the VTK scene for a live-edit preview.

        This intentionally does not emit molecule_modified, because live sliders
        may update dozens of times per second. Emitting full GUI refresh signals
        on every tick makes the coordinate/summary panes and tree update during
        dragging and can look like the structure is vibrating.
        """
        if not self.refresh_geometry_only(render=True, source="preview_geometry_after_edit"):
            self.refresh_scene(reset_camera=False)
        self.selection_changed.emit()

    def update_geometry_after_edit(self) -> None:
        if self.molecule is not None:
            self.molecule.modified = True
            mark_molecule_geometry_changed(self.molecule)
        if not self.refresh_geometry_only(render=True, source="update_geometry_after_edit"):
            self.refresh_scene(reset_camera=False)
        self.selection_changed.emit()
        self.molecule_modified.emit()

    def attach_cube(self, cube: Optional[CubeData], *, isovalue: Optional[float] = None) -> None:
        if self.molecule is None:
            return
        self.molecule.cube = cube
        if isovalue is not None:
            self.mo_isovalue = max(0.0, float(isovalue))
        elif cube is not None:
            rng = cube.scalar_range
            suggested = max(abs(rng[0]), abs(rng[1])) * 0.10
            if suggested > 1e-10:
                self.mo_isovalue = suggested
        self.refresh_mo_display()
    def clear_cube_display(self) -> None:
        """Turn off the currently displayed MO/density cube without altering geometry."""
        if self.molecule is not None:
            self.molecule.cube = None
        self.refresh_mo_display()
    def current_view_center(self) -> Optional[Tuple[float, float, float]]:
        camera = self.renderer.GetActiveCamera()
        if camera is None:
            return None
        focal = camera.GetFocalPoint()
        try:
            center = (float(focal[0]), float(focal[1]), float(focal[2]))
        except Exception:
            return None
        if not np.all(np.isfinite(np.asarray(center, dtype=np.float64))):
            return None
        return center

    @perf_traced_method("gui.molecule_view.refresh_mo_display")
    def refresh_mo_display(self, render: bool = True) -> None:
        self._remove_actors(self.mo_actors)
        self.mo_actors.clear()
        if self.molecule is None or self.molecule.cube is None:
            self._sync_scene_layers()
            if render:
                self._render()
            return
        cube = self.molecule.cube
        if self.mo_mode == "Point cloud":
            actors = _make_cube_point_cloud_actors(cube.image, self.mo_isovalue, self.mo_opacity)
        else:
            wire = self.mo_mode == "Wireframe"
            actors = _rendering_orbitals_module().make_cube_contour_actors_for_cube(cube, self.mo_isovalue, self.mo_opacity, wire)
        for actor in actors:
            self._add_actor(actor, SceneLayer.ORBITAL)
            self.mo_actors.append(actor)
        self._sync_scene_layers()
        if render:
            self._render()

