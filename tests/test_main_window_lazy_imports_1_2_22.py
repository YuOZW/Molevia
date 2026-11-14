from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _run_clean_script(source: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    env["MOLEVIA_VTK_PREWARM_POLICY"] = "never"
    return subprocess.run(
        [sys.executable, "-c", source],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
        timeout=45,
    )


def test_main_window_class_resolution_skips_optional_feature_implementations() -> None:
    script = r'''
import sys
from molecule_editor.gui.main_window import MainWindow

for name in (
    "molecule_editor.builder.commands",
    "molecule_editor.core.export_plans",
    "molecule_editor.core.visual_presets",
    "molecule_editor.gui.calculation_browser.actions",
    "molecule_editor.gui.calculation_browser.tool_area",
    "molecule_editor.settings.diagnostics",
):
    assert name not in sys.modules, name
assert MainWindow.__name__ == "MainWindow"
'''
    result = _run_clean_script(script)
    assert result.returncode == 0, result.stderr or result.stdout


def test_empty_main_window_keeps_calculation_browser_implementation_lazy() -> None:
    script = r'''
import sys
from PySide6 import QtWidgets
from molecule_editor.gui.main_window import MainWindow

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
window = MainWindow()
window.show()
app.processEvents()
assert "molecule_editor.gui.calculation_browser.actions" not in sys.modules
assert "molecule_editor.gui.calculation_browser.tool_area" not in sys.modules
placeholder = window.findChild(QtWidgets.QLabel, "lazy_empty_tool_area_placeholder")
assert placeholder is not None
assert window._calculation_molecules_for(None) == []
assert "molecule_editor.gui.calculation_browser.actions" in sys.modules
assert "molecule_editor.gui.calculation_browser.tool_area" not in sys.modules
window.close()
app.processEvents()
'''
    result = _run_clean_script(script)
    assert result.returncode == 0, result.stderr or result.stdout


def test_settings_public_api_resolves_only_requested_module() -> None:
    script = r'''
import sys
import molecule_editor.settings as settings

assert "molecule_editor.settings.registry" not in sys.modules
assert "molecule_editor.settings.scopes" not in sys.modules
assert settings.SettingScope.RUNTIME.value == "runtime"
assert "molecule_editor.settings.scopes" in sys.modules
assert "molecule_editor.settings.registry" not in sys.modules
'''
    result = _run_clean_script(script)
    assert result.returncode == 0, result.stderr or result.stdout


def test_empty_startup_profile_keeps_optional_calculation_modules_unloaded(tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    output = tmp_path / "empty.json"
    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    env["MOLEVIA_VTK_PREWARM_POLICY"] = "never"
    result = subprocess.run(
        [
            sys.executable,
            "tools/profile_startup.py",
            "--json-out",
            str(output),
        ],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
        timeout=45,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    import json

    payload = json.loads(output.read_text(encoding="utf-8"))
    loaded = set(payload.get("runtime_snapshots", [])[-1].get("heavy_modules_loaded", []))
    assert payload["available"] is True
    final_modules = set(payload["module_deltas"][-1].get("new_modules", []))
    assert "molecule_editor.gui.calculation_browser.tool_area" not in final_modules
    assert "molecule_editor.gui.calculation_browser.actions" not in final_modules
    assert not any(name.startswith("vtkmodules") for name in loaded)
