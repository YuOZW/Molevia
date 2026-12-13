from __future__ import annotations

import zipfile
from pathlib import Path

from tools.make_github_upload_zip import PackageOptions, build_github_upload_zip, should_exclude


def _write(path: Path, text: str = "x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _names(zip_path: Path) -> set[str]:
    with zipfile.ZipFile(zip_path) as zf:
        return set(zf.namelist())


def test_github_upload_zip_excludes_local_build_and_large_fixture_dirs(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _write(root / "main.py")
    _write(root / "README.md")
    _write(root / "molecule_editor" / "__init__.py")
    _write(root / "tests" / "test_smoke.py")
    _write(root / "docs" / "developer" / "release" / "distribution.md")
    _write(root / "test_calculation_logs" / "water.xyz")
    _write(root / "dist" / "old.zip")
    _write(root / ".git" / "config")
    _write(root / "molecule_editor" / "__pycache__" / "models.cpython.pyc")
    _write(root / "debug.tmp")
    _write(root / "AGENTS.md")
    _write(root / "import_profile_latest.json")
    _write(root / "importtime_latest.log")
    _write(root / "test_results_and_fix_proposals.md")
    _write(root / "water.xyz")

    out = tmp_path / "Molevia_github_upload.zip"
    result = build_github_upload_zip(PackageOptions(root=root, output=out))

    assert result.file_count == 5
    assert result.sha256
    names = _names(out)
    assert "main.py" in names
    assert "README.md" in names
    assert "molecule_editor/__init__.py" in names
    assert "tests/test_smoke.py" in names
    assert "docs/developer/release/distribution.md" in names
    assert not any(name.startswith("test_calculation_logs/") for name in names)
    assert not any(name.startswith("dist/") for name in names)
    assert not any("__pycache__" in name for name in names)
    assert not any(name.startswith(".git/") for name in names)
    assert "debug.tmp" not in names
    assert "AGENTS.md" not in names
    assert "import_profile_latest.json" not in names
    assert "importtime_latest.log" not in names
    assert "test_results_and_fix_proposals.md" not in names
    assert "water.xyz" not in names
    assert out.with_suffix(".manifest.json").exists()


def test_github_upload_zip_can_include_test_calculation_logs_when_requested(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _write(root / "main.py")
    _write(root / "test_calculation_logs" / "water.xyz")
    _write(root / "test_calculation_logs" / "run" / "output.log")
    _write(root / "test_calculation_logs" / ".env")
    _write(root / "test_calculation_logs" / "__pycache__" / "data.pyc")
    _write(root / "test_calculation_logs_private.md")

    out = tmp_path / "with_test_calculation_logs.zip"
    build_github_upload_zip(PackageOptions(root=root, output=out, include_test_calculation_logs=True))

    assert _names(out) == {"main.py", "test_calculation_logs/water.xyz", "test_calculation_logs/run/output.log"}


def test_github_upload_zip_prefix_is_applied_safely(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _write(root / "main.py")
    out = tmp_path / "prefixed.zip"

    build_github_upload_zip(PackageOptions(root=root, output=out, prefix="Molevia"))

    assert _names(out) == {"Molevia/main.py"}


def test_github_upload_exclusion_predicates_cover_unsafe_paths() -> None:
    assert should_exclude("../outside.py", is_dir=False)
    assert should_exclude("/absolute.py", is_dir=False)
    assert should_exclude("test_calculation_logs/water.xyz", is_dir=False)
    assert should_exclude("molecule_editor/__pycache__", is_dir=True)
    assert should_exclude("dist/Molevia.zip", is_dir=False)
    assert should_exclude("AGENTS.md", is_dir=False)
    assert should_exclude("import_profile_latest.json", is_dir=False)
    assert should_exclude("importtime_latest.log", is_dir=False)
    assert should_exclude("test_results_and_fix_proposals.md", is_dir=False)
    assert should_exclude("water.xyz", is_dir=False)
    assert not should_exclude("tests/test_smoke.py", is_dir=False)
    assert not should_exclude("docs/developer/release/distribution.md", is_dir=False)


def test_github_upload_zip_keeps_nested_xtb_fixture_dirs(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _write(root / "main.py")
    _write(root / "tests" / "fixtures" / "xtb" / "charges", "0.1 -0.1\n")
    _write(root / "sample_project" / "xtb" / "water.xyz", "2\nwater\nH 0 0 0\nH 1 0 0\n")

    out = tmp_path / "with_nested_xtb.zip"
    build_github_upload_zip(PackageOptions(root=root, output=out))

    names = _names(out)
    assert "tests/fixtures/xtb/charges" in names
    assert "sample_project/xtb/water.xyz" in names
