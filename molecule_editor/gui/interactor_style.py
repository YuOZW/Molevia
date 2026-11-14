from __future__ import annotations

from typing import Callable, Optional
import time

from vtkmodules.vtkInteractionStyle import vtkInteractorStyleTrackballCamera
from vtkmodules.vtkRenderingCore import vtkRenderer
from molecule_editor.utils.lazy_numpy import np


class ConfigurableDragRotateStyle(vtkInteractorStyleTrackballCamera):
    """Interactor style with configurable left/right camera rotation drag."""

    def __init__(
        self,
        renderer: vtkRenderer,
        pick_callback: Callable[[int, int], None],
        double_click_callback: Optional[Callable[[int, int], None]] = None,
        interaction_started_callback: Optional[Callable[[], None]] = None,
        interaction_finished_callback: Optional[Callable[[], None]] = None,
        camera_changed_callback: Optional[Callable[[], None]] = None,
        render_callback: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__()
        self.renderer = renderer
        self.pick_callback = pick_callback
        self.double_click_callback = double_click_callback
        self.interaction_started_callback = interaction_started_callback
        self.interaction_finished_callback = interaction_finished_callback
        self.camera_changed_callback = camera_changed_callback
        self.render_callback = render_callback
        self.rotation_sensitivity = 1.0
        self.rotation_mouse_button = "right"
        self.left_drag_threshold_px = 4
        self._left_press_position: tuple[int, int] | None = None
        self._left_pick_pending = False
        self._left_dragging = False
        # A custom wheel zoom is used instead of vtkInteractorStyleTrackballCamera's
        # default wheel handler so each wheel notch changes the scale more gently.
        self.wheel_zoom_factor = 1.055
        self.min_distance = 0.1
        self.max_distance = 1.0e6
        self.min_parallel_scale = 0.01
        self.max_parallel_scale = 1.0e5
        self.camera_callback_throttle_ms = 100.0
        self._last_camera_callback_monotonic = 0.0
        self._pending_camera_callback = False
        self._right_dragging = False
        self._middle_dragging = False
        self._left_dragging = False
        self._left_pick_pending = False
        self._left_press_position = None
        self._ignore_next_mouse_move = False
        self.AddObserver("LeftButtonPressEvent", self._on_left_button_press)
        self.AddObserver("LeftButtonReleaseEvent", self._on_left_button_release)
        self.AddObserver("LeftButtonDoubleClickEvent", self._on_left_button_double_click)
        self.AddObserver("RightButtonPressEvent", self._on_right_button_press)
        self.AddObserver("RightButtonReleaseEvent", self._on_right_button_release)
        self.AddObserver("MiddleButtonPressEvent", self._on_middle_button_press)
        self.AddObserver("MiddleButtonReleaseEvent", self._on_middle_button_release)
        self.AddObserver("MouseMoveEvent", self._on_mouse_move)
        self.AddObserver("MouseWheelForwardEvent", self._on_mouse_wheel_forward)
        self.AddObserver("MouseWheelBackwardEvent", self._on_mouse_wheel_backward)

    def set_rotation_mouse_button(self, value: str) -> None:
        button = str(value or "right").strip().lower()
        self.rotation_mouse_button = button if button in {"left", "right"} else "right"
        self.reset_interaction_state(force_button_up=True)

    def set_rotation_sensitivity(self, value: float) -> None:
        self.rotation_sensitivity = max(0.05, min(float(value), 10.0))
        if hasattr(self, "SetMotionFactor"):
            self.SetMotionFactor(10.0 * self.rotation_sensitivity)

    def set_wheel_zoom_factor(self, value: float) -> None:
        self.wheel_zoom_factor = max(1.005, min(float(value), 2.0))

    def set_zoom_limits(self, min_distance: float, max_distance: float, min_parallel_scale: float, max_parallel_scale: float) -> None:
        self.min_distance = max(1.0e-6, float(min_distance))
        self.max_distance = max(self.min_distance * 1.01, float(max_distance))
        self.min_parallel_scale = max(1.0e-6, float(min_parallel_scale))
        self.max_parallel_scale = max(self.min_parallel_scale * 1.01, float(max_parallel_scale))
        self._clamp_camera_zoom()

    def set_camera_callback_throttle_ms(self, value: float) -> None:
        self.camera_callback_throttle_ms = max(0.0, float(value))

    def _clamp_camera_zoom(self) -> None:
        camera = self.renderer.GetActiveCamera()
        if camera is None:
            return
        if camera.GetParallelProjection():
            camera.SetParallelScale(max(self.min_parallel_scale, min(float(camera.GetParallelScale()), self.max_parallel_scale)))
            return
        pos = np.asarray(camera.GetPosition(), dtype=np.float64)
        focal = np.asarray(camera.GetFocalPoint(), dtype=np.float64)
        vec = pos - focal
        dist = float(np.linalg.norm(vec))
        if dist < 1.0e-12:
            vec = np.array([0.0, 0.0, 1.0], dtype=np.float64)
            dist = 1.0
        clamped = max(self.min_distance, min(dist, self.max_distance))
        if abs(clamped - dist) > 1.0e-12:
            camera.SetPosition(*(focal + vec / dist * clamped))
            near = max(clamped * 1.0e-3, 1.0e-4)
            far = max(clamped + self.max_distance, near * 100.0)
            camera.SetClippingRange(near, far)

    def _notify_camera_changed(self, *, force: bool = False) -> None:
        self._clamp_camera_zoom()
        if self.camera_changed_callback is None:
            return
        if force or not (self._left_dragging or self._right_dragging or self._middle_dragging) or self.camera_callback_throttle_ms <= 0.0:
            self._last_camera_callback_monotonic = time.monotonic()
            self._pending_camera_callback = False
            self.camera_changed_callback()
            return
        now = time.monotonic()
        if self._last_camera_callback_monotonic <= 0.0:
            self._last_camera_callback_monotonic = now
            self._pending_camera_callback = False
            self.camera_changed_callback()
            return
        elapsed_ms = (now - self._last_camera_callback_monotonic) * 1000.0
        if elapsed_ms >= self.camera_callback_throttle_ms:
            self._last_camera_callback_monotonic = now
            self._pending_camera_callback = False
            self.camera_changed_callback()
        else:
            self._pending_camera_callback = True

    def _is_zoom_at_limit(self, zoom_in: bool) -> bool:
        camera = self.renderer.GetActiveCamera()
        if camera is None:
            return True
        eps = 1.0e-6
        if camera.GetParallelProjection():
            scale = float(camera.GetParallelScale())
            if zoom_in:
                return scale <= self.min_parallel_scale * (1.0 + eps)
            return scale >= self.max_parallel_scale * (1.0 - eps)
        pos = np.asarray(camera.GetPosition(), dtype=np.float64)
        focal = np.asarray(camera.GetFocalPoint(), dtype=np.float64)
        dist = float(np.linalg.norm(pos - focal))
        if zoom_in:
            return dist <= self.min_distance * (1.0 + eps)
        return dist >= self.max_distance * (1.0 - eps)

    def _modifier_active(self) -> bool:
        interactor = self.GetInteractor()
        if interactor is None:
            return False
        for getter in ("GetShiftKey", "GetControlKey", "GetAltKey"):
            if hasattr(interactor, getter):
                try:
                    if int(getattr(interactor, getter)()):
                        return True
                except Exception:
                    pass
        return False

    def _on_left_button_press(self, obj, event) -> None:  # noqa: ANN001
        interactor = self.GetInteractor()
        x, y = interactor.GetEventPosition()
        if hasattr(interactor, "GetRepeatCount") and int(interactor.GetRepeatCount()) >= 2:
            self._left_pick_pending = False
            if self.double_click_callback is not None:
                self.double_click_callback(int(x), int(y))
            return
        if self.rotation_mouse_button != "left" or self._modifier_active():
            self.pick_callback(int(x), int(y))
            return
        self.reset_interaction_state(force_button_up=True, ignore_next_mouse_move=False)
        self._left_press_position = (int(x), int(y))
        self._left_pick_pending = True
        self._left_dragging = False

    def _on_left_button_release(self, obj, event) -> None:  # noqa: ANN001
        if self.rotation_mouse_button != "left":
            return
        interactor = self.GetInteractor()
        x, y = interactor.GetEventPosition()
        if self._left_dragging:
            self._left_dragging = False
            self._left_pick_pending = False
            self._left_press_position = None
            self.OnLeftButtonUp()
            self._notify_camera_changed(force=True)
            if self.interaction_finished_callback is not None:
                self.interaction_finished_callback()
            return
        if self._left_pick_pending:
            self._left_pick_pending = False
            self._left_press_position = None
            self.pick_callback(int(x), int(y))

    def _on_left_button_double_click(self, obj, event) -> None:  # noqa: ANN001
        interactor = self.GetInteractor()
        x, y = interactor.GetEventPosition()
        if self.double_click_callback is not None:
            self.double_click_callback(int(x), int(y))

    def reset_interaction_state(self, *, force_button_up: bool = False, ignore_next_mouse_move: bool = False) -> None:
        """Release stale internal drag state held by the VTK interactor.

        Menu popups can interrupt the normal VTK button-down/button-up stream.
        In that case VTK's C++ base class can retain a button-down state even
        when the Python flags are already false.  `force_button_up=True` is used
        for menu/focus resets and sends button-up events unconditionally.
        """
        if force_button_up or self._right_dragging or self._left_dragging:
            try:
                self.OnLeftButtonUp()
            except Exception:
                pass
            try:
                self.OnRightButtonUp()
            except Exception:
                pass
        if force_button_up or self._middle_dragging:
            try:
                self.OnMiddleButtonUp()
            except Exception:
                pass
        self._right_dragging = False
        self._middle_dragging = False
        self._left_dragging = False
        self._left_pick_pending = False
        self._left_press_position = None
        self._ignore_next_mouse_move = bool(ignore_next_mouse_move)
        self._sync_last_event_position()

    def _sync_last_event_position(self) -> None:
        interactor = self.GetInteractor()
        if interactor is None:
            return
        try:
            x, y = interactor.GetEventPosition()
            if hasattr(interactor, "SetLastEventPosition"):
                interactor.SetLastEventPosition(int(x), int(y))
        except Exception:
            pass

    def _on_right_button_press(self, obj, event) -> None:  # noqa: ANN001
        if self.rotation_mouse_button != "right":
            return
        self.reset_interaction_state(force_button_up=True, ignore_next_mouse_move=False)
        self._sync_last_event_position()
        self._right_dragging = True
        if self.interaction_started_callback is not None:
            self.interaction_started_callback()
        self.set_rotation_sensitivity(self.rotation_sensitivity)
        self.OnLeftButtonDown()

    def _on_right_button_release(self, obj, event) -> None:  # noqa: ANN001
        if not self._right_dragging:
            return
        self._right_dragging = False
        self.OnLeftButtonUp()
        self._notify_camera_changed(force=True)
        if self.interaction_finished_callback is not None:
            self.interaction_finished_callback()

    def _on_middle_button_press(self, obj, event) -> None:  # noqa: ANN001
        self.reset_interaction_state(force_button_up=True, ignore_next_mouse_move=False)
        self._sync_last_event_position()
        self._middle_dragging = True
        if self.interaction_started_callback is not None:
            self.interaction_started_callback()
        self.OnMiddleButtonDown()

    def _on_middle_button_release(self, obj, event) -> None:  # noqa: ANN001
        if not self._middle_dragging:
            return
        self._middle_dragging = False
        self.OnMiddleButtonUp()
        self._notify_camera_changed(force=True)
        if self.interaction_finished_callback is not None:
            self.interaction_finished_callback()

    def _on_mouse_move(self, obj, event) -> None:  # noqa: ANN001
        if self._ignore_next_mouse_move:
            self._ignore_next_mouse_move = False
            self._sync_last_event_position()
            return
        if self.rotation_mouse_button == "left" and self._left_pick_pending and self._left_press_position is not None:
            interactor = self.GetInteractor()
            x, y = interactor.GetEventPosition()
            dx = int(x) - self._left_press_position[0]
            dy = int(y) - self._left_press_position[1]
            if dx * dx + dy * dy >= int(self.left_drag_threshold_px) ** 2:
                self._left_pick_pending = False
                self._left_dragging = True
                self._sync_last_event_position()
                if self.interaction_started_callback is not None:
                    self.interaction_started_callback()
                self.set_rotation_sensitivity(self.rotation_sensitivity)
                self.OnLeftButtonDown()
            else:
                return
        if not (self._left_dragging or self._right_dragging or self._middle_dragging):
            return
        self.OnMouseMove()
        self._notify_camera_changed()

    def _apply_wheel_zoom(self, *, zoom_in: bool) -> None:
        camera = self.renderer.GetActiveCamera()
        if camera is None:
            return
        factor = float(self.wheel_zoom_factor)
        if camera.GetParallelProjection():
            scale = float(camera.GetParallelScale())
            target = scale / factor if zoom_in else scale * factor
            target = max(self.min_parallel_scale, min(target, self.max_parallel_scale))
            camera.SetParallelScale(target)
        else:
            camera.Dolly(factor if zoom_in else 1.0 / factor)
        try:
            self.renderer.ResetCameraClippingRange()
        except Exception:
            pass

    def _render_after_wheel_zoom(self) -> None:
        if self.render_callback is not None:
            self.render_callback()
            return
        interactor = self.GetInteractor()
        if interactor is None:
            return
        try:
            interactor.Render()
        except Exception:
            pass

    def _on_mouse_wheel_forward(self, obj, event) -> None:  # noqa: ANN001
        if self._is_zoom_at_limit(zoom_in=True):
            self._clamp_camera_zoom()
            return
        if self.interaction_started_callback is not None:
            self.interaction_started_callback()
        self._apply_wheel_zoom(zoom_in=True)
        self._notify_camera_changed(force=True)
        self._render_after_wheel_zoom()
        if self.interaction_finished_callback is not None:
            self.interaction_finished_callback()

    def _on_mouse_wheel_backward(self, obj, event) -> None:  # noqa: ANN001
        if self._is_zoom_at_limit(zoom_in=False):
            self._clamp_camera_zoom()
            return
        if self.interaction_started_callback is not None:
            self.interaction_started_callback()
        self._apply_wheel_zoom(zoom_in=False)
        self._notify_camera_changed(force=True)
        self._render_after_wheel_zoom()
        if self.interaction_finished_callback is not None:
            self.interaction_finished_callback()


# Backward-compatible import name used by existing tests/plugins.
RightDragRotateStyle = ConfigurableDragRotateStyle
