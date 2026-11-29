from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

from molecule_editor.crystal.cif_reader import read_cif_crystal
from molecule_editor.crystal.initial_display import build_initial_cif_display_molecule
from molecule_editor.crystal.scene_storage import capture_crystal_scene, read_crystal_scene, write_crystal_scene


def _molecule(tmp_path):
    source = tmp_path / "source.cif"
    source.write_bytes(Path("tests/fixtures/crystal/disorder_adp.cif").read_bytes())
    return build_initial_cif_display_molecule(read_cif_crystal(str(source)))


def _field(tmp_path, molecule):
    from molecule_editor.crystal.external_field import read_external_field

    path = tmp_path / "density.cube"
    path.write_text("""Synthetic density
Known 2 by 2 by 2 grid
 0 0.0 0.0 0.0
 -2 1.0 0.0 0.0
 -2 0.0 1.0 0.0
 -2 0.0 0.0 1.0
 0.0 0.0 0.0 0.0 1.0 1.0 1.0 1.0
""", encoding="utf-8")
    return read_external_field(path, molecule, settings={
        "quantity": "electron_density", "scalar_unit": "e/angstrom^3", "isovalue": 0.5,
    })


def test_external_field_scene_snapshot_is_immutable_and_restores_in_new_process(tmp_path):
    mol = _molecule(tmp_path)
    field = _field(tmp_path, mol)
    mol.metadata["crystal_external_fields"] = [field]
    camera = {"position": [2, 3, 10], "focal_point": [0, 0, 0], "view_up": [0, 1, 0], "parallel_scale": 4}
    snapshot = capture_crystal_scene(mol, camera=camera)
    frozen = json.loads(snapshot)["molecule"]["metadata"]["crystal_external_fields"]
    field["display"]["opacity"] = 0.1
    path = tmp_path / "field.molevia-scene"
    write_crystal_scene(path, snapshot)
    restored = read_crystal_scene(path)

    assert restored.metadata["crystal_external_fields"] == frozen
    assert restored.metadata["crystal_scene_camera"] == camera
    assert not any(issue.get("code") == "unknown_scene_fields" for issue in restored.metadata["crystal_scene_issues"])
    code = """import json, sys
from pathlib import Path
from molecule_editor.crystal.scene_storage import read_crystal_scene
path = Path(sys.argv[1])
saved = json.loads(path.read_bytes())
mol = read_crystal_scene(path)
assert mol.metadata['crystal_external_fields'] == saved['molecule']['metadata']['crystal_external_fields']
assert mol.metadata['crystal_scene_camera'] == saved['camera']
assert len(mol.metadata['crystal_external_fields'][0]['surface']['points']) > 0
"""
    result = subprocess.run([sys.executable, "-c", code, str(path)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("change", ["changed", "missing"])
def test_external_field_source_change_is_reported_but_embedded_surface_is_preserved(tmp_path, change):
    mol = _molecule(tmp_path)
    field = _field(tmp_path, mol)
    mol.metadata["crystal_external_fields"] = [field]
    path = tmp_path / "field.molevia-scene"
    write_crystal_scene(path, capture_crystal_scene(mol))
    source = Path(field["source"]["path"])
    if change == "missing":
        source.unlink()
    else:
        source.write_text("changed input", encoding="utf-8")
    restored = read_crystal_scene(path)

    assert restored.metadata["crystal_external_fields"][0]["surface"] == field["surface"]
    expected = "external_source_unavailable" if change == "missing" else "external_source_changed"
    assert any(issue.get("layer_id") == field["id"] and issue.get("code") == expected
               for issue in restored.metadata["crystal_scene_issues"])


def test_external_field_embedded_data_hash_and_duplicate_ids_are_validated(tmp_path):
    mol = _molecule(tmp_path)
    field = _field(tmp_path, mol)
    mol.metadata["crystal_external_fields"] = [field]
    payload = json.loads(capture_crystal_scene(mol))
    payload["molecule"]["metadata"]["crystal_external_fields"][0]["display"]["opacity"] = 0.1
    path = tmp_path / "changed.molevia-scene"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="external field hash"):
        read_crystal_scene(path)
    mol.metadata["crystal_external_fields"].append(deepcopy(field))
    with pytest.raises(ValueError, match="duplicate external field IDs"):
        capture_crystal_scene(mol)


def test_external_field_embeds_through_comparison_panels(tmp_path):
    from molecule_editor.crystal.comparison_figure import ComparisonPanel, CrystalComparison, read_crystal_comparison, write_crystal_comparison

    mol = _molecule(tmp_path)
    field = _field(tmp_path, mol)
    mol.metadata["crystal_external_fields"] = [field]
    snapshot = capture_crystal_scene(mol)
    target = tmp_path / "compare.molevia-comparison"
    write_crystal_comparison(target, CrystalComparison((ComparisonPanel("first", snapshot), ComparisonPanel("second", snapshot))))
    restored = read_crystal_comparison(target)
    for panel in restored.panels:
        assert panel.molecule(target).metadata["crystal_external_fields"] == [field]


def test_external_field_relative_path_and_declared_target_survive_scene_storage(tmp_path):
    mol = _molecule(tmp_path)
    field = _field(tmp_path, mol)
    field["source"]["path"] = Path(field["source"]["path"]).name
    field["declared_target"] = {"source_sha256": "different-source"}
    mol.metadata["crystal_external_fields"] = [field]
    path = tmp_path / "relative.molevia-scene"
    write_crystal_scene(path, capture_crystal_scene(mol))
    restored = read_crystal_scene(path)

    assert restored.metadata["crystal_external_fields"] == [field]
    layer_issues = [issue for issue in restored.metadata["crystal_scene_issues"] if issue.get("layer_id") == field["id"]]
    assert any(issue["code"] == "external_target_mismatch" for issue in layer_issues)
    assert not any(issue["code"] in {"external_source_changed", "external_source_unavailable"} for issue in layer_issues)


def test_external_field_future_schema_is_rejected_before_scene_capture(tmp_path):
    mol = _molecule(tmp_path)
    field = _field(tmp_path, mol)
    field["schema_version"] = 2
    mol.metadata["crystal_external_fields"] = [field]
    with pytest.raises(ValueError, match="external field schema version"):
        capture_crystal_scene(mol)
