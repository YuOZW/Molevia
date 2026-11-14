from __future__ import annotations

"""Small helpers for throttling camera view-center persistence.

The GUI uses these helpers to reduce high-frequency Python signal emissions
during camera drag operations while still preserving the final focal point.
The module intentionally has no Qt or VTK dependency so it can be tested in
headless CI.
"""

from dataclasses import dataclass
from typing import Optional, Tuple

ViewCenter = Tuple[float, float, float]


@dataclass
class ViewCenterThrottleDecision:
    should_emit: bool
    center: Optional[ViewCenter]
    wait_ms: float = 0.0
    suppressed_count: int = 0


class ViewCenterThrottle:
    """Throttle repeated view-center updates and keep the last pending value."""

    def __init__(self, interval_ms: float = 100.0) -> None:
        self.interval_ms = max(0.0, float(interval_ms))
        self.last_emit_monotonic = 0.0
        self.pending_center: Optional[ViewCenter] = None
        self.suppressed_count = 0

    def record(self, center: ViewCenter, *, now: float, force: bool = False) -> ViewCenterThrottleDecision:
        normalized = (float(center[0]), float(center[1]), float(center[2]))
        if force or self.interval_ms <= 0.0 or self.last_emit_monotonic <= 0.0:
            self.last_emit_monotonic = float(now)
            suppressed = self.suppressed_count
            self.pending_center = None
            self.suppressed_count = 0
            return ViewCenterThrottleDecision(True, normalized, suppressed_count=suppressed)

        elapsed_ms = max(0.0, (float(now) - self.last_emit_monotonic) * 1000.0)
        if elapsed_ms >= self.interval_ms:
            self.last_emit_monotonic = float(now)
            suppressed = self.suppressed_count
            self.pending_center = None
            self.suppressed_count = 0
            return ViewCenterThrottleDecision(True, normalized, suppressed_count=suppressed)

        self.pending_center = normalized
        self.suppressed_count += 1
        return ViewCenterThrottleDecision(
            False,
            None,
            wait_ms=max(1.0, self.interval_ms - elapsed_ms),
            suppressed_count=self.suppressed_count,
        )

    def defer(self, center: ViewCenter) -> ViewCenterThrottleDecision:
        """Store *center* as pending without emitting during live interaction."""

        normalized = (float(center[0]), float(center[1]), float(center[2]))
        self.pending_center = normalized
        self.suppressed_count += 1
        return ViewCenterThrottleDecision(False, None, suppressed_count=self.suppressed_count)

    def flush(self, *, now: float) -> ViewCenterThrottleDecision:
        if self.pending_center is None:
            return ViewCenterThrottleDecision(False, None, suppressed_count=self.suppressed_count)
        center = self.pending_center
        suppressed = self.suppressed_count
        self.pending_center = None
        self.suppressed_count = 0
        self.last_emit_monotonic = float(now)
        return ViewCenterThrottleDecision(True, center, suppressed_count=suppressed)

    def clear(self) -> None:
        self.pending_center = None
        self.suppressed_count = 0
        self.last_emit_monotonic = 0.0
