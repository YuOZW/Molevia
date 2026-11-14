from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _require_module(name: str) -> None:
    if importlib.util.find_spec(name) is None:
        pytest.skip(f"{name} is required")


def _run_clean_python(code: str) -> None:
    """Run import-isolation checks without mutating pytest's module registry."""

    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_document_io_import_does_not_load_heavy_readers() -> None:
    _run_clean_python(
        r'''
import importlib
import sys
importlib.import_module("molecule_editor.core.document_io")
assert "molecule_editor.core.molecule_io" not in sys.modules
assert "molecule_editor.crystal.packing" not in sys.modules
assert "molecule_editor.core.fchk" not in sys.modules
assert "molecule_editor.core.gaussian_log" not in sys.modules
'''
    )


def test_reader_registry_is_lightweight() -> None:
    _run_clean_python(
        r'''
import sys
from molecule_editor.io.reader_registry import reader_spec_for_suffix
spec = reader_spec_for_suffix(".cif")
assert spec is not None
assert spec.module == "molecule_editor.core.molecule_io"
assert "molecule_editor.crystal.packing" not in sys.modules
assert "molecule_editor.core.fchk" not in sys.modules
'''
    )


def test_crystal_package_public_api_is_lazy() -> None:
    _run_clean_python(
        r'''
import importlib
import sys
crystal = importlib.import_module("molecule_editor.crystal")
assert "build_display_molecule" in crystal.__all__
assert "molecule_editor.crystal.packing" not in sys.modules
assert "molecule_editor.crystal.analysis" not in sys.modules
'''
    )


def test_calculation_browser_actions_import_does_not_load_gaussian_modules() -> None:
    _require_module("PySide6")
    _run_clean_python(
        r'''
import importlib
import sys
importlib.import_module("molecule_editor.gui.calculation_browser.actions")
assert "molecule_editor.core.gaussian" not in sys.modules
assert "molecule_editor.core.gaussian.scans" not in sys.modules
assert "molecule_editor.gui.calculation_browser.results_table" not in sys.modules
assert "molecule_editor.gui.calculation_browser.spectrum_panel" not in sys.modules
assert "molecule_editor.gui.calculation_browser.timeline_panel" not in sys.modules
'''
    )


def test_calculation_browser_package_exports_are_resolved_lazily() -> None:
    _require_module("PySide6")
    _run_clean_python(
        r'''
import importlib
import sys
pkg = importlib.import_module("molecule_editor.gui.calculation_browser")
assert "molecule_editor.gui.calculation_browser.results_table" not in sys.modules
assert "ResultsTableDialog" in pkg.__all__
dialog_type = pkg.ResultsTableDialog
assert dialog_type.__name__ == "ResultsTableDialog"
assert "molecule_editor.gui.calculation_browser.results_table" in sys.modules
'''
    )


def test_measurement_panel_import_does_not_load_measurements_module() -> None:
    _require_module("PySide6")
    _run_clean_python(
        r'''
import importlib
import sys
importlib.import_module("molecule_editor.gui.measurement_panel")
assert "molecule_editor.core.measurements" not in sys.modules
'''
    )


def test_main_window_view_state_import_does_not_load_measurements_module() -> None:
    _require_module("PySide6")
    _run_clean_python(
        r'''
import importlib
import sys
importlib.import_module("molecule_editor.gui.main_window_view_state")
assert "molecule_editor.core.measurements" not in sys.modules
'''
    )


def test_rendering_layers_import_does_not_load_vtk_minimal() -> None:
    _run_clean_python(
        r'''
import importlib
import sys
importlib.import_module("molecule_editor.rendering.layers")
assert "molecule_editor.vtk_minimal" not in sys.modules
'''
    )


def test_molecule_view_import_does_not_load_vtk_minimal() -> None:
    _require_module("PySide6")
    _run_clean_python(
        r'''
import importlib
import sys
importlib.import_module("molecule_editor.gui.molecule_view")
assert "molecule_editor.vtk_minimal" not in sys.modules
'''
    )
