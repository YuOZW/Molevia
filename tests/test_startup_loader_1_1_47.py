from __future__ import annotations

from types import SimpleNamespace

from molecule_editor.startup_loader import (
    StartupFileOpenPlan,
    build_startup_file_open_plan,
    schedule_startup_file_open,
)


def test_startup_file_open_plan_preserves_paths_and_ignored_values() -> None:
    def collect(_argv):
        return SimpleNamespace(paths=("water.xyz", "cell.cif"), ignored=("--verbose",), has_paths=True)

    plan = build_startup_file_open_plan(["main.py", "water.xyz"], collect_request=collect, delay_msec=5)

    assert plan.paths == ("water.xyz", "cell.cif")
    assert plan.ignored == ("--verbose",)
    assert plan.source == "startup"
    assert plan.delay_msec == 5
    assert plan.has_paths is True


def test_schedule_startup_file_open_uses_timer_and_startup_source() -> None:
    calls: list[tuple[str, object]] = []

    class StatusBar:
        def showMessage(self, message: str, timeout: int) -> None:
            calls.append(("status", (message, timeout)))

    class Window:
        def statusBar(self) -> StatusBar:
            return StatusBar()

        def open_paths(self, paths: list[str], **kwargs: object) -> None:
            calls.append(("open", (list(paths), dict(kwargs))))

    scheduled: list[tuple[int, object]] = []

    def single_shot(delay: int, callback):
        scheduled.append((delay, callback))

    plan = StartupFileOpenPlan(paths=("water.xyz",), source="startup", delay_msec=0)
    assert schedule_startup_file_open(Window(), plan, single_shot=single_shot) is True
    assert calls == [("status", ("起動時ファイルを読み込みます...", 3000))]
    assert len(scheduled) == 1
    delay, callback = scheduled[0]
    assert delay == 0
    callback()
    assert calls[-1] == ("open", (["water.xyz"], {"source": "startup"}))


def test_schedule_startup_file_open_noops_without_paths() -> None:
    called = False

    def single_shot(_delay: int, _callback) -> None:
        nonlocal called
        called = True

    assert schedule_startup_file_open(object(), StartupFileOpenPlan(paths=()), single_shot=single_shot) is False
    assert called is False
