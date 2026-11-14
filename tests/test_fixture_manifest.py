import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "tests" / "fixtures" / "manifest.json"
README = ROOT / "tests" / "fixtures" / "README.md"


def test_fixture_manifest_is_valid_and_versioned() -> None:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))

    assert data["version"] == 3
    assert "policy" in data
    assert isinstance(data["existing_fixtures"], list)
    assert isinstance(data["planned_fixtures"], list)
    assert data["existing_fixtures"]
    assert data["planned_fixtures"]


def test_existing_fixture_manifest_paths_exist() -> None:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))

    for entry in data["existing_fixtures"]:
        path = ROOT / entry["path"]
        assert path.exists(), f"Fixture path is listed but missing: {entry['path']}"
        assert entry["status"] == "available"
        assert entry["format"]
        assert entry["category"] in {"structure", "calculation", "volumetric", "crystal"}
        assert entry["purpose"]
        assert entry.get("license")
        assert isinstance(entry.get("expected", {}), dict)
        assert isinstance(entry.get("loadable", True), bool)
        assert isinstance(entry.get("release_include", True), bool)
        assert entry.get("roadmap_class")


def test_planned_fixture_manifest_covers_roadmap_file_classes() -> None:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    planned_formats = {entry["format"] for entry in data["planned_fixtures"]}

    assert "fchk" in planned_formats
    assert "cube" in planned_formats
    assert "cif" in planned_formats
    assert "gaussian-log" in planned_formats
    assert "lammps-dump" in planned_formats
    assert "fchk+cube" in planned_formats


def test_fixture_readme_documents_addition_rules() -> None:
    text = README.read_text(encoding="utf-8")

    assert "manifest.json" in text
    assert "test_calculation_logs" in text
    assert "Rules for adding fixtures" in text
    assert "1.1.94 real-file regression policy" in text
    assert "external heavy corpora" in text


def test_available_fixture_expected_values_are_smoke_checkable() -> None:
    from molecule_editor.core.lammps_dump import read_lammps_dump_dataset
    from molecule_editor.core.molecule_io import read_sdf_all, read_xyz

    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    by_id = {entry["id"]: entry for entry in data["existing_fixtures"]}

    water = read_xyz(str(ROOT / by_id["water_xyz"]["path"]))
    assert len(water.atoms) == by_id["water_xyz"]["expected"]["atom_count"]

    sdf = read_sdf_all(str(ROOT / by_id["water_sdf_properties"]["path"]))[0]
    assert len(sdf.atoms) == by_id["water_sdf_properties"]["expected"]["atom_count"]
    assert len(sdf.bonds) == by_id["water_sdf_properties"]["expected"]["bond_count"]

    dump = read_lammps_dump_dataset(ROOT / by_id["lammps_tiny_dump"]["path"])
    assert len(dump.frames) == by_id["lammps_tiny_dump"]["expected"]["frame_count"]
    assert len(dump.frames[0].molecule.atoms) == by_id["lammps_tiny_dump"]["expected"]["atom_count"]
