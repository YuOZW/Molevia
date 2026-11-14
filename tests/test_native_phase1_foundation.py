from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys

import pytest


def test_native_loader_status_shape() -> None:
    from molecule_editor.native import status

    st = status(refresh=True)
    data = st.to_dict()
    assert data["module_name"] == "molecule_editor._molevia_native"
    assert "available" in data
    assert "disabled" in data
    assert "import_error" in data


def test_native_disable_env_forces_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    import molecule_editor.native as native

    monkeypatch.setenv("MOLEVIA_DISABLE_NATIVE", "1")
    native.refresh_native_cache()
    try:
        st = native.status()
        assert st.disabled is True
        assert st.available is False
        assert native.native_module() is None
    finally:
        monkeypatch.delenv("MOLEVIA_DISABLE_NATIVE", raising=False)
        native.refresh_native_cache()



def test_native_backend_labels_and_diagnostics_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    import molecule_editor.native as native

    monkeypatch.setenv("MOLEVIA_DISABLE_NATIVE", "1")
    native.refresh_native_cache()
    native.reset_call_stats()
    try:
        st = native.status()
        assert native.backend_summary(st) == "Python fallback (native extension disabled)"
        assert native.backend_status_label(st) == "C++: 無効 / Python"
        tooltip = native.backend_status_tooltip(st)
        assert "Python実装にフォールバック" in tooltip
        report = native.diagnostics_text()
        assert "使用中のバックエンド: Python実装にフォールバック中（C++拡張は環境変数で無効化）" in report
        assert "実行カウンタ" in report
        assert "読み方" in report
    finally:
        monkeypatch.delenv("MOLEVIA_DISABLE_NATIVE", raising=False)
        native.refresh_native_cache()


def test_native_status_report_source_contains_gui_action() -> None:
    from pathlib import Path

    main_window = Path("molecule_editor/gui/main_window.py").read_text(encoding="utf-8")
    actions = Path("molecule_editor/gui/main_window_actions.py").read_text(encoding="utf-8")
    menus = Path("molecule_editor/gui/main_window_menus.py").read_text(encoding="utf-8")
    status_mixin = Path("molecule_editor/gui/main_window_status.py").read_text(encoding="utf-8")
    native_status = Path("molecule_editor/gui/main_window_native_status.py").read_text(encoding="utf-8")
    assert "create_main_window_actions" in main_window
    assert "native_status_action" in actions
    assert "C++アクセラレーション状態" in actions
    assert "native_status_action" not in menus
    assert "support_diagnostics_action" in menus
    assert "MainWindowNativeStatusMixin" in status_mixin
    assert "nativeBackendStatusLabel" in native_status
    assert "show_native_acceleration_status" in native_status

def test_native_status_reports_native_info_when_built() -> None:
    from molecule_editor.native import status

    st = status(refresh=True)
    if not st.available:
        pytest.skip(st.import_error or "native extension not built")
    assert st.module_path
    functions = set(st.info.get("functions", []))
    assert "esp_point_charges" in functions
    assert "esp_point_charges_grid" in functions
    assert "native_info" not in functions  # public kernels only
    assert st.info.get("language") == "c++17"


def test_native_call_stats_record_fallback_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    import molecule_editor.native as native
    from molecule_editor.core.models import Atom, Molecule
    from molecule_editor.core.esp_grid import GridSpec, evaluate_point_charge_esp_grid

    monkeypatch.setenv("MOLEVIA_DISABLE_NATIVE", "1")
    native.refresh_native_cache()
    native.reset_call_stats()
    try:
        mol = Molecule("q", "", [Atom("H", 0.0, 0.0, 0.0, charge=1.0)], [])
        evaluate_point_charge_esp_grid(mol, GridSpec(spacing=1.2, padding=1.0, max_axis_points=4))
        stats = native.call_stats()
        assert stats["esp_point_charges_grid"]["fallback"] >= 1
    finally:
        monkeypatch.delenv("MOLEVIA_DISABLE_NATIVE", raising=False)
        native.refresh_native_cache()


def test_check_native_acceleration_tool_json_runs() -> None:
    result = subprocess.run(
        [sys.executable, "tools/check_native_acceleration.py", "--json"],
        cwd=os.getcwd(),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    payload = json.loads(result.stdout)
    assert "status" in payload
    assert "backend" in payload
    assert payload["status"]["module_name"] == "molecule_editor._molevia_native"


def test_package_import_stays_lightweight_for_native_phase1() -> None:
    code = """
import sys, json
before=set(sys.modules)
import molecule_editor
new=set(sys.modules)-before
print(json.dumps({
  'has_qtwidgets': 'PySide6.QtWidgets' in sys.modules,
  'has_vtk': any(name == 'vtkmodules' or name.startswith('vtkmodules.') for name in sys.modules),
  'new_count': len(new),
}))
"""
    result = subprocess.run([sys.executable, "-c", code], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    payload = json.loads(result.stdout)
    assert payload["has_qtwidgets"] is False
    assert payload["has_vtk"] is False
