from __future__ import annotations

import ast
import importlib.util
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _top_level_vtk_imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names if alias.name.startswith("vtkmodules"))
        elif isinstance(node, ast.ImportFrom):
            module = str(node.module or "")
            if module.startswith("vtkmodules"):
                found.append(module)
    return found


def test_molecule_view_has_no_top_level_vtk_imports() -> None:
    path = ROOT / "molecule_editor" / "gui" / "molecule_view.py"
    assert _top_level_vtk_imports(path) == []
    source = path.read_text(encoding="utf-8")
    assert "load_vtk_view_classes()" in source
    assert "qvtk_widget_class(self)" in source


def test_main_window_uses_lazy_view_host_without_touching_qvtk_widget() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "main_window.py").read_text(encoding="utf-8")
    assert "from molecule_editor.gui.lazy_molecule_view import LazyMoleculeViewHost" in source
    assert "from molecule_editor.gui.molecule_view import VTKMoleculeView" not in source
    assert "self.view = LazyMoleculeViewHost(self)" in source
    assert "self.view.vtk_widget" not in source
    assert "self.view.view_initialized.connect(self._on_lazy_molecule_view_initialized)" in source


def test_measurement_panel_does_not_import_or_materialize_view_for_empty_state() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "measurement_panel.py").read_text(encoding="utf-8")
    assert "if TYPE_CHECKING:" in source
    assert "from molecule_editor.gui.molecule_view import VTKMoleculeView" in source
    assert "if mol is not None and hasattr(self.view, \"normalize_selection\")" in source


def test_lazy_host_keeps_concrete_import_inside_ensure_view() -> None:
    path = ROOT / "molecule_editor" / "gui" / "lazy_molecule_view.py"
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    assert not any(
        isinstance(node, ast.ImportFrom) and node.module == "molecule_editor.gui.molecule_view"
        for node in tree.body
    )
    ensure = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "ensure_view"
    )
    assert any(
        isinstance(node, ast.ImportFrom) and node.module == "molecule_editor.gui.molecule_view"
        for node in ast.walk(ensure)
    )
    assert "lazy_molecule_view.ensure_view_total" in source


def test_clean_subprocess_main_window_resolution_does_not_load_vtk() -> None:
    pytest.importorskip("PySide6")
    code = r'''
import importlib
import sys
importlib.import_module("molecule_editor.gui.main_window")
loaded = sorted(name for name in sys.modules if name == "vtkmodules" or name.startswith("vtkmodules."))
if loaded:
    raise SystemExit("VTK loaded during MainWindow resolution: " + ", ".join(loaded[:20]))
'''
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


def test_empty_main_window_keeps_qvtk_uninitialized() -> None:
    if importlib.util.find_spec("PySide6") is None or importlib.util.find_spec("vtkmodules") is None:
        pytest.skip("PySide6 and VTK are required")
    code = r'''
import os
import sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")
from PySide6 import QtWidgets
from molecule_editor.gui.main_window import MainWindow
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
window = MainWindow()
try:
    assert window.view.is_initialized is False
    assert "vtkmodules.qt.QVTKRenderWindowInteractor" not in sys.modules
    window.show()
    app.processEvents()
    assert window.view.is_initialized is False
    assert "vtkmodules.qt.QVTKRenderWindowInteractor" not in sys.modules
finally:
    window.close()
    app.processEvents()
'''
    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    env.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_startup_open_schedules_lazy_view_prewarm_after_loader_start() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "main_window_file_actions.py").read_text(encoding="utf-8")
    assert 'if source == "startup":' in source
    assert 'self._prewarm_startup_molecule_view()' in source
    assert 'QtCore.QTimer.singleShot(0, self._prewarm_startup_molecule_view)' not in source
    assert 'startup_span("file_open.startup_view_prewarm")' in source
