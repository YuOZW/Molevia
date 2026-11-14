from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_setup_py_imports_with_current_setuptools() -> None:
    result = subprocess.run(
        [sys.executable, "setup.py", "--name"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "molevia" in result.stdout.lower()


def test_setup_py_has_build_scripts_fallback_for_setuptools_82_plus() -> None:
    text = (ROOT / "setup.py").read_text(encoding="utf-8")
    assert "setuptools.command.build_scripts" in text
    assert "distutils.command.build_scripts" in text
    assert "setuptools._distutils.command.build_scripts" in text
    assert "except ModuleNotFoundError" in text
