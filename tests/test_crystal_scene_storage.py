from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.crystal.cif_reader import read_cif_crystal
from molecule_editor.crystal.initial_display import build_initial_cif_display_molecule
from molecule_editor.crystal.scene_storage import capture_crystal_scene, read_crystal_scene, write_crystal_scene


def _crystal_molecule(tmp_path):
    source = tmp_path / "source.cif"
    source.write_bytes(Path("tests/fixtures/crystal/disorder_adp.cif").read_bytes())
    return build_initial_cif_display_molecule(read_cif_crystal(str(source)))


def test_crystal_scene_preserves_source_and_display_after_restart(tmp_path):
    mol = _crystal_molecule(tmp_path)
    mol.metadata["crystal_figure_state"] = {
        "hidden": ["site-2"], "labels": {"site-1": {"text": "O1", "position": [12.0, 14.0]}},
        "contacts": [{"source": "cif_reported", "atoms": [0, 1]}],
    }
    mol.metadata["structure_settings"] = {"crystal.ellipsoid_probability": 0.43}
    mol.metadata["crystal_disorder_assembly_choices"] = {"A": "1"}
    mol.metadata["runtime_loader_handle"] = object()
    mol.metadata["crystal_structure"].metadata["_crystal_display_molecule_cache"] = {"unsavable": object()}
    camera = {"position": [1.0, 2.0, 3.0], "focal_point": [0.0, 0.0, 0.0], "view_up": [0.0, 1.0, 0.0], "parallel_scale": 4.5}
    export = {"width_mm": 88.0, "dpi": 600, "margin_mm": 3.0}
    path = tmp_path / "saved.molevia-scene"

    write_crystal_scene(path, capture_crystal_scene(mol, camera=camera, export=export))
    restored = read_crystal_scene(path)

    assert restored.read_only
    assert restored.metadata["crystal_scene_issues"] == []
    assert restored.metadata["crystal_scene_camera"] == camera
    assert restored.metadata["crystal_scene_export"] == export
    assert restored.metadata["crystal_figure_state"] == mol.metadata["crystal_figure_state"]
    assert restored.metadata["crystal_disorder_assembly_choices"] == {"A": "1"}
    assert "runtime_loader_handle" not in restored.metadata
    original = mol.metadata["crystal_structure"]
    crystal = restored.metadata["crystal_structure"]
    assert "_crystal_display_molecule_cache" not in crystal.metadata
    assert [site.raw_tags for site in crystal.sites_asym] == [site.raw_tags for site in original.sites_asym]
    assert [site.aniso_raw_tags for site in crystal.sites_asym] == [site.aniso_raw_tags for site in original.sites_asym]
    np.testing.assert_array_equal(crystal.sites_asym[0].uij, original.sites_asym[0].uij)
    assert [vars(bond) for bond in restored.bonds] == [vars(bond) for bond in mol.bonds]
    code = "from molecule_editor.crystal.scene_storage import read_crystal_scene; import sys; m=read_crystal_scene(sys.argv[1]); assert len(m.atoms)>0; assert not m.metadata['crystal_scene_issues']; assert m.metadata['crystal_scene_camera']['parallel_scale']==4.5"
    result = subprocess.run([sys.executable, "-c", code, str(path)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr


def test_snapshot_keeps_unsaved_editable_structure_and_is_immutable(tmp_path):
    mol = Molecule("edited", str(tmp_path / "original.xyz"), [Atom("O", 0, 0, 0), Atom("H", 1, 0, 0)], [Bond(0, 1)], modified=True)
    mol.metadata["bond_properties"] = {"0-1": {"user_override": True}}
    mol.metadata["crystal_figure_state"] = {"hidden": [1]}
    snapshot = capture_crystal_scene(mol)
    mol.atoms[1].x = 9
    mol.metadata["crystal_figure_state"]["hidden"].clear()
    mol.bonds.clear()
    path = tmp_path / "edited.molevia-scene"
    write_crystal_scene(path, snapshot)
    restored = read_crystal_scene(path)

    assert restored.atoms[1].x == 1
    assert restored.bonds == [Bond(0, 1)]
    assert restored.metadata["crystal_figure_state"] == {"hidden": [1]}
    assert restored.metadata["bond_properties"] == {"0-1": {"user_override": True}}
    assert restored.modified
    assert not restored.read_only
    assert restored.path == str(path)
    assert restored.metadata["crystal_scene_source_path"] == str(tmp_path / "original.xyz")


def test_reopening_figure_keeps_contact_evidence_without_reanalysis(tmp_path, monkeypatch):
    from molecule_editor.crystal import figure_state
    from molecule_editor.core.geometry_stats import mark_molecule_geometry_changed

    mol = _crystal_molecule(tmp_path)
    mol.metadata["crystal_figure_state"] = {"contact_types": ["hbond"]}
    rows = [{
        "type": "hbond", "contact_id": "candidate:scene-check", "source": "geometry_candidate",
        "atoms": [0, 1], "line": [0, 1], "criteria": {"max_da": 3.1}, "distance": 2.9,
    }]
    figure_state.cache_crystal_figure_contacts(mol, {"hbond"}, rows)
    path = tmp_path / "contacts.molevia-scene"
    write_crystal_scene(path, capture_crystal_scene(mol))
    restored = read_crystal_scene(path)

    def unexpected_analysis(*_args, **_kwargs):
        raise AssertionError("Saved contacts were reanalyzed")

    monkeypatch.setattr(figure_state, "analyze_crystal_figure_contacts", unexpected_analysis)
    assert figure_state.resolve_figure_presentation(restored).contacts == tuple(rows)

    mol.atoms[0].x += 0.5
    mark_molecule_geometry_changed(mol)
    assert figure_state.cached_crystal_figure_contacts(mol, {"hbond"}) is None
    updated = json.loads(capture_crystal_scene(mol))
    assert "crystal_figure_contact_data" not in updated["molecule"]["metadata"]


@pytest.mark.parametrize("change, expected", [("changed", "source_changed"), ("missing", "source_unavailable")])
def test_source_change_keeps_embedded_identity(tmp_path, change, expected):
    mol = _crystal_molecule(tmp_path)
    path = tmp_path / "saved.molevia-scene"
    write_crystal_scene(path, capture_crystal_scene(mol))
    source = Path(mol.path)
    if change == "changed":
        source.write_text("data_replaced\n", encoding="utf-8")
    else:
        source.unlink()
    restored = read_crystal_scene(path)
    assert [issue["code"] for issue in restored.metadata["crystal_scene_issues"]] == [expected]
    assert restored.metadata["crystal_instances"][0]["label"] == mol.metadata["crystal_instances"][0]["label"]
    assert restored.atoms == mol.atoms


def test_unresolved_instance_is_reported_without_rebinding(tmp_path):
    mol = _crystal_molecule(tmp_path)
    mol.metadata["crystal_instances"][0]["site_index"] = 1234
    path = tmp_path / "unresolved.molevia-scene"
    write_crystal_scene(path, capture_crystal_scene(mol))
    restored = read_crystal_scene(path)
    assert restored.metadata["crystal_scene_issues"][0]["code"] == "unresolved_instance"
    assert restored.metadata["crystal_instances"][0]["site_index"] == 1234


@pytest.mark.parametrize("version", [None, 0, 2, True])
def test_unsupported_schema_rejected_before_write(tmp_path, version):
    mol = _crystal_molecule(tmp_path)
    data = json.loads(capture_crystal_scene(mol))
    data["schema_version"] = version
    path = tmp_path / "existing.molevia-scene"
    path.write_bytes(b"existing content")
    with pytest.raises(ValueError, match="schema version"):
        write_crystal_scene(path, json.dumps(data).encode())
    assert path.read_bytes() == b"existing content"


def test_changed_revision_fails_and_atomic_write_cleans_temporary(tmp_path, monkeypatch):
    mol = _crystal_molecule(tmp_path)
    path = tmp_path / "saved.molevia-scene"
    snapshot = capture_crystal_scene(mol)
    write_crystal_scene(path, snapshot)

    import molecule_editor.crystal.scene_storage as storage

    def fail_replace(source, destination):
        raise OSError("simulated write failure")

    monkeypatch.setattr(storage.os, "replace", fail_replace)
    with pytest.raises(OSError, match="simulated"):
        write_crystal_scene(path, snapshot)
    assert path.read_bytes() == snapshot
    assert not list(tmp_path.glob("*.tmp"))

    data = json.loads(snapshot)
    data["molecule"]["atoms"][0]["x"] = 123.0
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="revision hash"):
        read_crystal_scene(path)
