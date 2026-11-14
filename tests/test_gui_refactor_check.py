from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_gui_refactor_check_passes_for_project_sources() -> None:
    completed = subprocess.run(
        [sys.executable, "tools/gui_refactor_check.py", "molecule_editor"],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout


def test_static_checks_are_part_of_release_builder() -> None:
    text = (ROOT / "tools" / "build_release.py").read_text(encoding="utf-8")
    assert "tools/static_name_check.py" in text
    assert "tools/gui_refactor_check.py" in text
