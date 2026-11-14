from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_package_import_does_not_import_gui_or_vtk() -> None:
    code = (
        "import sys; "
        "import molecule_editor; "
        "blocked = [name for name in sys.modules "
        "if name == 'vtkmodules' or name.startswith('vtkmodules.') "
        "or name == 'PySide6.QtWidgets']; "
        "print('\\n'.join(blocked)); "
        "raise SystemExit(1 if blocked else 0)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_pypi_entrypoints_keep_native_gui_launcher_separate_from_cli_launcher() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert not project.get("gui-scripts")
    assert project["scripts"]["molevia-cli"] == "molecule_editor.app:main"
    assert project["scripts"]["molecular-editor-cli"] == "molecule_editor.app:main"
    assert "molevia" not in project["scripts"]
    assert "molecular-editor" not in project["scripts"]
