from __future__ import annotations

from pathlib import Path

from tools.package_source import iter_files


def _write(path: Path, text: str = "x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _relpaths(root: Path) -> set[str]:
    return {path.relative_to(root).as_posix() for path in iter_files(root)}


def test_package_source_excludes_local_only_files_and_large_artifact_dirs(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _write(root / "molecule_editor" / "__init__.py", "")
    _write(root / ".pytest_cache" / "v" / "cache.txt")
    _write(root / "pkg" / "__pycache__" / "mod.cpython-313.pyc")
    _write(root / "test_calculation_logs" / "water.xyz")
    _write(root / "test_calculation_logs_gui_test_report.md")
    _write(root / "README.md")
    _write(root / "AGENTS.md")
    _write(root / "import_profile_latest.json")
    _write(root / "importtime_latest.log")
    _write(root / "test_results_and_fix_proposals.md")
    _write(root / "water.xyz")
    _write(root / "build" / "generated.tmp")
    _write(root / "dist" / "generated.zip")
    _write(root / "molecule_editor" / "assets" / "icons" / "light" / "build" / "build_mode.svg", "<svg></svg>")

    names = _relpaths(root)

    assert "README.md" in names
    assert not any(name.startswith(".pytest_cache/") for name in names)
    assert not any("/__pycache__/" in f"/{name}/" for name in names)
    assert not any(name.startswith("test_calculation_logs/") for name in names)
    assert "test_calculation_logs_gui_test_report.md" not in names
    assert not any(name.startswith("build/") for name in names)
    assert not any(name.startswith("dist/") for name in names)
    assert "AGENTS.md" not in names
    assert "import_profile_latest.json" not in names
    assert "importtime_latest.log" not in names
    assert "test_results_and_fix_proposals.md" not in names
    assert "water.xyz" not in names
    assert "molecule_editor/assets/icons/light/build/build_mode.svg" in names
