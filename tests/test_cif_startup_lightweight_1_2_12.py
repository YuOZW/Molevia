from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys


def _minimal_cif() -> str:
    return """data_one
_cell_length_a 10
_cell_length_b 10
_cell_length_c 10
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_space_group_name_H-M_alt 'P 1'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
C1 C 0.10 0.20 0.30
O1 O 0.22 0.20 0.30
"""


def _run_clean(tmp_path: Path, script: str) -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path.cwd())
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_cif_initial_open_does_not_load_scipy_or_spglib(tmp_path: Path) -> None:
    path = tmp_path / "one.cif"
    path.write_text(_minimal_cif(), encoding="utf-8")
    payload = _run_clean(
        tmp_path,
        f"""
import json, sys
from molecule_editor.core.molecule_io import read_cif_all
mols = read_cif_all({str(path)!r})
crystal = mols[0].metadata['crystal_structure']
print(json.dumps({{
    'scipy': 'scipy' in sys.modules,
    'spglib': 'spglib' in sys.modules,
    'pending_standardization': crystal.metadata.get('standardization_pending'),
    'pending_diagnostics': crystal.metadata.get('cif_diagnostics_pending'),
    'bond_count': len(mols[0].bonds),
}}))
""",
    )
    assert payload["scipy"] is False
    assert payload["spglib"] is False
    assert payload["pending_standardization"] is True
    assert payload["pending_diagnostics"] is True
    assert payload["bond_count"] == 1


def test_lazy_crystal_analysis_computes_and_caches_results(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "one.cif"
    path.write_text(_minimal_cif(), encoding="utf-8")

    from molecule_editor.core.molecule_io import read_cif_all
    from molecule_editor.crystal import lazy_analysis

    crystal = read_cif_all(str(path))[0].metadata["crystal_structure"]
    calls = {"standardization": 0, "diagnostics": 0}

    class _Summary:
        def as_dict(self):
            return {"available": True, "hall_number": 1, "international_symbol": "P 1", "message": ""}

    def fake_standardization(_crystal):
        calls["standardization"] += 1
        return _Summary()

    class _Diagnostic:
        def as_dict(self):
            return {"severity": "info", "code": "cif.test", "message": "ok", "section": "CIF", "label": "", "raw_tag": ""}

    class _Report:
        diagnostics = (_Diagnostic(),)

        def as_dict(self):
            return {"name": "one", "diagnostics": [self.diagnostics[0].as_dict()], "diagnostic_count": 1}

    def fake_diagnostics(_crystal):
        calls["diagnostics"] += 1
        return _Report()

    monkeypatch.setattr(lazy_analysis, "_compute_standardization", fake_standardization)
    monkeypatch.setattr(lazy_analysis, "_compute_diagnostics", fake_diagnostics)

    first_std = lazy_analysis.ensure_crystal_standardization(crystal)
    second_std = lazy_analysis.ensure_crystal_standardization(crystal)
    first_diag = lazy_analysis.ensure_cif_diagnostics(crystal)
    second_diag = lazy_analysis.ensure_cif_diagnostics(crystal)

    assert first_std is second_std
    assert first_diag is second_diag
    assert calls == {"standardization": 1, "diagnostics": 1}
    assert crystal.metadata["standardization_pending"] is False
    assert crystal.metadata["cif_diagnostics_pending"] is False


def test_crystal_display_skips_general_bond_order_postprocess(monkeypatch) -> None:
    from molecule_editor.core.bond_order_inference import apply_auto_bond_order_inference_if_needed
    from molecule_editor.core.models import Atom, Bond, Molecule

    mol = Molecule(
        name="crystal display",
        path="",
        atoms=[Atom("C", 0, 0, 0), Atom("O", 1.2, 0, 0)],
        bonds=[Bond(0, 1, 1)],
        source_format="cif",
        read_only=True,
        metadata={"tree_kind": "crystal", "crystal_view": True, "document_kind": "crystal"},
    )

    called = {"value": False}

    def fail_apply(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
        called["value"] = True
        raise AssertionError("general bond-order inference must not run")

    monkeypatch.setattr("molecule_editor.core.bond_order_inference.apply_auto_bond_order_inference", fail_apply)
    assert apply_auto_bond_order_inference_if_needed(mol, mode="conservative") is None
    assert called["value"] is False


def test_initial_display_import_does_not_eagerly_import_scipy(tmp_path: Path) -> None:
    payload = _run_clean(
        tmp_path,
        """
import json, sys
import molecule_editor.crystal.initial_display
print(json.dumps({'scipy': 'scipy' in sys.modules}))
""",
    )
    assert payload["scipy"] is False


def test_packing_has_no_top_level_ckdtree_import() -> None:
    source = Path("molecule_editor/crystal/packing.py").read_text(encoding="utf-8")
    assert "from scipy.spatial import cKDTree" not in source


def test_non_crystal_molecule_keeps_general_bond_order_postprocess(monkeypatch) -> None:
    from molecule_editor.core import bond_order_inference as module
    from molecule_editor.core.models import Atom, Bond, Molecule

    mol = Molecule(
        name="ordinary",
        path="",
        atoms=[Atom("C", 0, 0, 0), Atom("O", 1.2, 0, 0)],
        bonds=[Bond(0, 1, 1)],
        source_format="xyz",
        metadata={},
    )
    sentinel = object()
    calls = {"count": 0}

    def fake_apply(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
        calls["count"] += 1
        return sentinel

    monkeypatch.setattr(module, "apply_auto_bond_order_inference", fake_apply)
    assert module.apply_auto_bond_order_inference_if_needed(mol, mode="conservative") is sentinel
    assert calls["count"] == 1


def test_profiled_cif_startup_keeps_scipy_and_spglib_unloaded(tmp_path: Path) -> None:
    import importlib.util

    if importlib.util.find_spec("PySide6") is None or importlib.util.find_spec("vtkmodules") is None:
        return
    path = tmp_path / "profile.cif"
    output = tmp_path / "profile.json"
    path.write_text(_minimal_cif(), encoding="utf-8")
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    result = subprocess.run(
        [
            sys.executable,
            "tools/profile_startup.py",
            "--startup-open",
            str(path),
            "--wait-for-file-load",
            "--json-out",
            str(output),
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(output.read_text(encoding="utf-8"))
    heavy = set(payload["heavy_modules_loaded"])
    assert not any(name == "scipy" or name.startswith("scipy.") for name in heavy)
    assert not any(name == "spglib" or name.startswith("spglib.") for name in heavy)
    spans = payload["startup_trace"]["span_summary"]
    assert "cif.standardization" not in spans
    assert "cif.diagnostics" not in spans
    postprocess = spans.get("file_dispatcher.postprocess")
    assert postprocess is None or postprocess["total_seconds"] < 0.01
