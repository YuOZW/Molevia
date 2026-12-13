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
    from tools.make_github_upload_zip import PUBLIC_SAMPLE_FILES as github_samples
    from tools.package_source import PUBLIC_SAMPLE_FILES as release_samples

    # The local directory can also hold private evaluation datasets.
    manifest = ROOT / "sample_project" / "manifest.json"
    files = json.loads(manifest.read_text(encoding="utf-8"))["files"]
    public = {"sample_project/manifest.json", *(f"sample_project/{name}" for name in files)}
    assert public == release_samples == github_samples
    for name in public:
        path = ROOT / name
        assert path.stat().st_size < 100_000, f"sample fixture is too large for source release: {path}"
