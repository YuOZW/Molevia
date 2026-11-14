from __future__ import annotations

"""Qt-independent structure-builder presentation metrics.

Keeping these values outside the widget module makes the requested icon scales
explicit and testable without importing PySide6 or VTK.
"""

BASE_BUILDER_ICON_SIZE = (88, 59)
PERIODIC_GEOMETRY_ICON_SCALE = 1.2
FUNCTIONAL_GROUP_ICON_SCALE = 2.0


def scaled_icon_size(scale: float) -> tuple[int, int]:
    width, height = BASE_BUILDER_ICON_SIZE
    return (max(1, round(width * float(scale))), max(1, round(height * float(scale))))


PERIODIC_GEOMETRY_ICON_SIZE = scaled_icon_size(PERIODIC_GEOMETRY_ICON_SCALE)
FUNCTIONAL_GROUP_ICON_SIZE = scaled_icon_size(FUNCTIONAL_GROUP_ICON_SCALE)

__all__ = [
    "BASE_BUILDER_ICON_SIZE",
    "FUNCTIONAL_GROUP_ICON_SCALE",
    "FUNCTIONAL_GROUP_ICON_SIZE",
    "PERIODIC_GEOMETRY_ICON_SCALE",
    "PERIODIC_GEOMETRY_ICON_SIZE",
    "scaled_icon_size",
]
