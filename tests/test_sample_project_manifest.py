import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_sample_project_manifest_lists_existing_files() -> None:
    manifest_path = ROOT / "sample_project" / "manifest.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert data["stage"] == 20
    assert {"remote_gaussian", "xtb", "psi4", "lammps", "crystal"}.issubset(set(data["workflows"]))
    for rel in data["files"]:
        assert (ROOT / "sample_project" / rel).exists(), rel


def test_sample_project_keeps_examples_tiny() -> None:
    for path in (ROOT / "sample_project").rglob("*"):
        if path.is_file():
            assert path.stat().st_size < 100_000, f"sample fixture is too large for source release: {path}"
