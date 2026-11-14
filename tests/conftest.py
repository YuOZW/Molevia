from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import tempfile


# Never let tests persist interactive preferences into the developer's AppData
# or the packaged defaults.  Individual tests can still override either path.
_TEST_SETTINGS_ROOT = Path(tempfile.gettempdir()) / f"molevia-pytest-{os.getpid()}"
os.environ.setdefault("MOLEVIA_APP_SETTINGS_PATH", str(_TEST_SETTINGS_ROOT / "app_settings.json"))
os.environ.setdefault("MOLEVIA_PREFERENCES_PATH", str(_TEST_SETTINGS_ROOT / "preferences.json"))


def _has_module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


MISSING_PYSIDE6 = not _has_module("PySide6")
MISSING_VTK = not _has_module("vtkmodules")

# Tests that directly or indirectly import these modules need the optional GUI /
# VTK stack.  They should run in the full Windows application environment and
# skip cleanly in dependency-light source-validation environments.
VTK_IMPORT_MARKERS = (
    "molecule_editor.core.molecule_io",
    "molecule_editor.core.document_io",
    "molecule_editor.core.rdkit_io",
    "molecule_editor.core.molden",
    "molecule_editor.core.orca_log",
    "molecule_editor.core.psi4_output",
    "molecule_editor.core.xtb_results",
    "molecule_editor.core.fchk",
    "molecule_editor.core.ux_exports",
    "molecule_editor.rendering.atoms",
    "molecule_editor.rendering.bonds",
    "molecule_editor.rendering.labels",
    "molecule_editor.rendering.layers",
    "molecule_editor.rendering.orbitals",
    "molecule_editor.rendering.volume",
    "vtkmodules",
)

PYSIDE_IMPORT_MARKERS = (
    "from PySide6",
    "import PySide6",
    "molecule_editor.gui.",
    "molecule_editor.app",
)


def pytest_ignore_collect(collection_path, config):  # type: ignore[no-untyped-def]
    path = Path(str(collection_path))
    if path.suffix != ".py" or path.name == "conftest.py":
        return False
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        text = path.read_text(encoding="cp932")
    if MISSING_PYSIDE6 and any(marker in text for marker in PYSIDE_IMPORT_MARKERS):
        return True
    if MISSING_VTK and any(marker in text for marker in VTK_IMPORT_MARKERS):
        return True
    return False
