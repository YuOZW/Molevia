# Wheel guard policy

Molevia uses mouse-wheel gestures for 3D navigation.  Numeric Qt controls placed near the VTK view must therefore not change values just because the pointer is hovering over them during zooming or scrolling.

## Default guarded widgets

The global `WheelValueChangeGuard` ignores wheel events for:

- `QComboBox`
- `QSpinBox` / `QDoubleSpinBox` and other `QAbstractSpinBox` subclasses
- `QSlider`

Custom widgets should use `NoWheelComboBox`, `NoWheelSpinBox`, `NoWheelDoubleSpinBox`, `NoWheelSlider`, or set the `molevia_ignore_wheel` property through `disable_wheel(widget)`.

## Intentional opt-in

A widget that genuinely needs wheel editing can set `molevia_allow_wheel=True` or use `allow_wheel_value_change(widget)`.  This opt-in should be rare and documented in the widget code, because accidental wheel edits are hard to notice in molecular setup dialogs.

## Do not guard the VTK view

The molecule view itself must keep wheel zoom enabled.  Wheel guard rules apply to value widgets, not `QVTKRenderWindowInteractor` or camera interaction handlers.
