from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_gui_regression_checklist_is_stepwise_and_covers_recent_hotfixes() -> None:
    text = (ROOT / "docs/developer/gui_regression_checklist.md").read_text(encoding="utf-8")
    required = [
        "## 0. Test metadata",
        "## 1. Startup",
        "## 2. File loading and tree selection",
        "tab must not switch",
        "combo/spin/slider",
        "MoleculeView wheel zoom",
        "copy the result table",
    ]
    for needle in required:
        assert needle in text


def test_gui_regression_results_template_exists() -> None:
    path = ROOT / "docs/developer/gui_regression_results_template.md"
    assert path.exists()
    text = path.read_text(encoding="utf-8")
    assert "Environment" in text
    assert "Pass / Fail" in text
    assert "Issue / notes" in text
