from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from tools.make_github_release_zip import (
    HELP_DOC_FILES,
    ROOT_FILES,
    ReleasePackageOptions,
    build_github_release_zip,
    iter_github_release_files,
    should_exclude_runtime_path,
)


def _write(path: Path, text: str = "x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _names(zip_path: Path) -> set[str]:
    with zipfile.ZipFile(zip_path) as zf:
        return set(zf.namelist())


def _make_minimal_repo(root: Path) -> None:
    for relative in ROOT_FILES | HELP_DOC_FILES:
        _write(root / relative)
    _write(root / "molecule_editor" / "__init__.py")
    _write(root / "molecule_editor" / "app.py")
    _write(root / "molecule_editor" / "element_config.json", "{}")
    _write(root / "molecule_editor" / "assets" / "icons" / "catalog.json", "{}")


def test_github_release_zip_contains_only_runtime_source_and_user_help(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _make_minimal_repo(root)
    _write(root / "tests" / "test_smoke.py")
    _write(root / "test_calculation_logs" / "water.xyz")
    _write(root / "tools" / "smoke_check.py")
    _write(root / "sample_project" / "README.md")
    _write(root / "docs" / "developer" / "codex.md")
    _write(root / "dist" / "old.zip")
    _write(root / "molecule_editor" / "__pycache__" / "app.cpython.pyc")
    _write(root / "molecule_editor" / "debug.tmp")

    out = tmp_path / "Molevia_github_release.zip"
    result = build_github_release_zip(ReleasePackageOptions(root=root, output=out))

    assert result.file_count == len(ROOT_FILES) + len(HELP_DOC_FILES) + 4
    assert result.sha256
    names = _names(out)
    for relative in ROOT_FILES | HELP_DOC_FILES:
        assert relative in names
    assert "molecule_editor/__init__.py" in names
    assert "molecule_editor/app.py" in names
    assert "molecule_editor/element_config.json" in names
    assert "molecule_editor/assets/icons/catalog.json" in names
    assert not any(name.startswith("tests/") for name in names)
    assert not any(name.startswith("test_calculation_logs/") for name in names)
    assert not any(name.startswith("tools/") for name in names)
    assert not any(name.startswith("sample_project/") for name in names)
    assert not any(name.startswith("dist/") for name in names)
    assert "docs/developer/codex.md" not in names
    assert not any("__pycache__" in name for name in names)
    assert "molecule_editor/debug.tmp" not in names
    assert out.with_suffix(".manifest.json").exists()


def test_github_release_zip_can_omit_docs_explicitly(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _make_minimal_repo(root)
    out = tmp_path / "no_docs.zip"

    build_github_release_zip(ReleasePackageOptions(root=root, output=out, include_docs=False))

    names = _names(out)
    assert "README.md" in names
    assert "molecule_editor/app.py" in names
    assert not any(name.startswith("docs/") for name in names)


def test_github_release_zip_prefix_is_applied_safely(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _make_minimal_repo(root)
    out = tmp_path / "prefixed.zip"

    build_github_release_zip(ReleasePackageOptions(root=root, output=out, prefix="Molevia"))

    assert all(name.startswith("Molevia/") for name in _names(out))


@pytest.mark.parametrize("prefix", ["../bad", "/absolute"])
def test_github_release_zip_rejects_unsafe_prefix(tmp_path: Path, prefix: str) -> None:
    root = tmp_path / "repo"
    _make_minimal_repo(root)

    with pytest.raises(ValueError):
        build_github_release_zip(ReleasePackageOptions(root=root, output=tmp_path / "bad.zip", prefix=prefix))


def test_github_release_selection_fails_when_required_root_file_is_missing(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _make_minimal_repo(root)
    (root / "requirements.txt").unlink()

    with pytest.raises(FileNotFoundError, match="requirements.txt"):
        iter_github_release_files(root)


def test_github_release_exclusion_predicates_cover_non_runtime_paths() -> None:
    assert should_exclude_runtime_path("../outside.py", is_dir=False)
    assert should_exclude_runtime_path("/absolute.py", is_dir=False)
    assert should_exclude_runtime_path("tests/test_smoke.py", is_dir=False)
    assert should_exclude_runtime_path("test_calculation_logs/water.xyz", is_dir=False)
    assert should_exclude_runtime_path("tools/smoke_check.py", is_dir=False)
    assert should_exclude_runtime_path("sample_project/README.md", is_dir=False)
    assert should_exclude_runtime_path("molecule_editor/__pycache__", is_dir=True)
    assert should_exclude_runtime_path("molecule_editor/app.pyc", is_dir=False)
    assert not should_exclude_runtime_path("molecule_editor/app.py", is_dir=False)
    assert not should_exclude_runtime_path("docs/user/quick_start.md", is_dir=False)
