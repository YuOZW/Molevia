from __future__ import annotations

from molecule_editor.app_startup import collect_startup_open_request


def test_collect_startup_open_request_ignores_qt_platform_args() -> None:
    req = collect_startup_open_request(["main.py", "-platform", "windows:darkmode=0", "sample.xyz"])
    assert req.paths == ("sample.xyz",)
    assert "-platform" in req.ignored
    assert "windows:darkmode=0" in req.ignored


def test_collect_startup_open_request_supports_literal_separator() -> None:
    req = collect_startup_open_request(["main.py", "--", "-strange.xyz"])
    assert req.paths == ("-strange.xyz",)


def test_collect_startup_open_request_ignores_unknown_non_files() -> None:
    req = collect_startup_open_request(["main.py", "--profile-startup", "notes.txt", "a.cif"])
    assert req.paths == ("a.cif",)
    assert "notes.txt" in req.ignored


def test_collect_startup_open_request_recognizes_comparison_scene() -> None:
    assert collect_startup_open_request(["main.py", "study.molevia-comparison"]).paths == ("study.molevia-comparison",)
