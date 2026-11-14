from __future__ import annotations

from molecule_editor.gui.view_center_throttle import ViewCenterThrottle


def test_view_center_throttle_emits_first_and_suppresses_until_interval() -> None:
    throttle = ViewCenterThrottle(interval_ms=100.0)

    first = throttle.record((1.0, 2.0, 3.0), now=10.0)
    assert first.should_emit is True
    assert first.center == (1.0, 2.0, 3.0)

    second = throttle.record((2.0, 3.0, 4.0), now=10.050)
    assert second.should_emit is False
    assert second.center is None
    assert second.wait_ms > 0.0

    third = throttle.record((3.0, 4.0, 5.0), now=10.099)
    assert third.should_emit is False
    assert third.suppressed_count == 2

    fourth = throttle.record((4.0, 5.0, 6.0), now=10.101)
    assert fourth.should_emit is True
    assert fourth.center == (4.0, 5.0, 6.0)
    assert fourth.suppressed_count == 2


def test_view_center_throttle_flushes_last_pending_center() -> None:
    throttle = ViewCenterThrottle(interval_ms=100.0)
    assert throttle.record((0.0, 0.0, 0.0), now=1.0).should_emit is True
    assert throttle.record((1.0, 1.0, 1.0), now=1.010).should_emit is False
    assert throttle.record((2.0, 2.0, 2.0), now=1.020).should_emit is False

    flushed = throttle.flush(now=1.030)
    assert flushed.should_emit is True
    assert flushed.center == (2.0, 2.0, 2.0)
    assert flushed.suppressed_count == 2
    assert throttle.flush(now=1.040).should_emit is False


def test_view_center_throttle_force_bypasses_interval() -> None:
    throttle = ViewCenterThrottle(interval_ms=100.0)
    assert throttle.record((0.0, 0.0, 0.0), now=1.0).should_emit is True
    assert throttle.record((1.0, 1.0, 1.0), now=1.010).should_emit is False

    forced = throttle.record((2.0, 2.0, 2.0), now=1.020, force=True)
    assert forced.should_emit is True
    assert forced.center == (2.0, 2.0, 2.0)
    assert forced.suppressed_count == 1
