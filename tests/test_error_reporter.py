from __future__ import annotations

import pytest

pytest.importorskip("PySide6")


def test_exception_report_contains_japanese_summary_and_traceback() -> None:
    from molecule_editor.gui.error_reporter import build_exception_report

    try:
        raise RuntimeError("boom")
    except RuntimeError as exc:
        report = build_exception_report(type(exc), exc, exc.__traceback__, context="テスト")

    assert report.title == "Molevia エラー"
    assert "予期しないエラー" in report.summary
    assert "RuntimeError" in report.summary
    assert "テスト" in report.summary
    assert "raise RuntimeError" in report.details
