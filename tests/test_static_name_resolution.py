from __future__ import annotations

import importlib
import importlib.util
import pkgutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OPTIONAL_DEPENDENCY_ROOTS = {"PySide6", "vtkmodules", "rdkit", "gemmi", "spglib"}


def test_static_name_check_passes_for_project_sources() -> None:
    completed = subprocess.run(
        [sys.executable, "tools/static_name_check.py", "molecule_editor"],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout


def _missing_optional_from_exception(exc: BaseException) -> str | None:
    if not isinstance(exc, ModuleNotFoundError):
        return None
    missing_name = str(getattr(exc, "name", "") or "")
    root = missing_name.split(".")[0]
    if root in OPTIONAL_DEPENDENCY_ROOTS and importlib.util.find_spec(root) is None:
        return root
    return None


def test_importable_modules_import_cleanly_when_optional_dependencies_are_available() -> None:
    import molecule_editor

    failures: list[str] = []
    skipped: list[str] = []
    for module_info in pkgutil.walk_packages(molecule_editor.__path__, molecule_editor.__name__ + "."):
        try:
            importlib.import_module(module_info.name)
        except Exception as exc:  # pragma: no cover - failure path should show details
            optional_root = _missing_optional_from_exception(exc)
            if optional_root:
                skipped.append(f"{module_info.name}: missing optional dependency {optional_root}")
                continue
            failures.append(f"{module_info.name}: {type(exc).__name__}: {exc}")
    assert not failures, "\n".join(failures)
    # Keep the skip path visible when running in dependency-light CI, but do not
    # fail simply because PySide6/VTK are not installed.
    assert isinstance(skipped, list)
