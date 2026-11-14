from __future__ import annotations

import ast
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _class_methods(relative: str, class_name: str) -> set[str]:
    tree = ast.parse((ROOT / relative).read_text(encoding="utf-8"))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == class_name)
    return {node.name for node in cls.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def test_file_tree_mixin_owns_tree_label_refresh_after_preferences_refactor() -> None:
    methods = _class_methods("molecule_editor/gui/main_window_file_tree.py", "MainWindowFileTreeMixin")
    assert "_update_tree_for_molecule" in methods


def test_atom_property_commit_path_keeps_tree_refresh_available() -> None:
    main = (ROOT / "molecule_editor/gui/main_window.py").read_text(encoding="utf-8")
    view_state = (ROOT / "molecule_editor/gui/main_window_view_state.py").read_text(encoding="utf-8")
    assert "self._update_tree_for_molecule(mol)" in main
    assert "self._update_tree_for_molecule(mol)" in view_state


def test_atom_property_undo_redo_subprocess_finishes_when_qt_vtk_available() -> None:
    if importlib.util.find_spec("PySide6") is None or importlib.util.find_spec("vtkmodules") is None:
        pytest.skip("PySide6/VTK are not installed in this test environment")

    script = r'''
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MOLEVIA_DISABLE_VTK_RENDER", "1")
os.environ.setdefault("MOLEVIA_SUPPRESS_MODAL_DIALOGS", "1")
from PySide6 import QtWidgets
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.property_editors import AtomPropertyEditModel
from molecule_editor.gui.main_window import MainWindow
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
win = MainWindow()
mol = Molecule("formamide", "formamide.mol", [Atom("C",0,0,0), Atom("O",1.2,0,0), Atom("N",-1.2,0,0)], [Bond(0,1,2), Bond(0,2,1)], source_format="mol")
win._add_molecule(mol, activate=True)
app.processEvents()
model = AtomPropertyEditModel.from_molecule(mol, 0)
model.element = "O"
model.formal_charge = -1
model.isotope = 18
model.radical_electrons = 1
model.frozen = True
assert win.apply_atom_property_model(model)
win.undo()
win.redo()
win.close()
print("ok")
'''
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(ROOT),
        text=True,
        capture_output=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ok" in result.stdout
