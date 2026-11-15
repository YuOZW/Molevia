from __future__ import annotations

"""Create a minimal ZIP asset for GitHub Releases.

This packager is intentionally stricter than ``make_github_upload_zip.py``.
It creates a user-facing source/runtime archive rather than a repository handoff:
application package, launchers, runtime requirements, README, and the in-app help
Markdown files.  Tests, development tools, fixtures, caches, and generated build
outputs are excluded by construction.
"""

import argparse
import hashlib
import os
import json
import sys
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from molecule_editor.version import APP_VERSION_LABEL, VERSION_SLUG
from molecule_editor.core.docs_manifest import runtime_help_paths
from tools.sync_packaged_docs import sync_packaged_docs
FIXED_ZIP_TIMESTAMP = (2024, 1, 1, 0, 0, 0)

# Small root-level files that a user needs to run the source release.
ROOT_FILES = {
    "main.py",
    "molecular_editor.py",
    "README.md",
    "LICENSE",
    "requirements.txt",
    "requirements-lock-win.txt",
    "pyproject.toml",
    "MANIFEST.in",
    "setup.py",
}

# Keep only user/runtime help docs referenced by the Help menu.  Development,
# Codex, testing, architecture, and GUI-regression docs are intentionally omitted
# from the GitHub Release asset.
HELP_DOC_FILES = {f"docs/{rel}" for rel in runtime_help_paths(PROJECT_ROOT)}


PACKAGE_DIR = "molecule_editor"
NATIVE_SOURCE_DIR = "native"

EXCLUDED_DIR_NAMES = {
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".git",
    ".venv",
    "venv",
    "env",
    "build",
    "dist",
}
EXCLUDED_FILE_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini", "AGENTS.md", "import_profile_latest.json", "importtime_latest.log", "test_results_and_fix_proposals.md", "water.xyz"}
EXCLUDED_SUFFIXES = {
    ".pyc",
    ".pyo",
    ".tmp",
    ".temp",
    ".bak",
    ".orig",
    ".rej",
    ".zip",
    ".7z",
    ".rar",
    ".tar",
    ".gz",
    ".bz2",
    ".xz",
    ".so",
    ".pyd",
    ".dll",
    ".dylib",
}

# Top-level paths explicitly not part of a minimal GitHub Release asset.
OMITTED_TOP_LEVEL = {
    "tests",
    "test_calculation_logs",
    "tools",
    "sample_project",
    "dist",
    "build",
}


@dataclass(frozen=True)
class ReleasePackageOptions:
    root: Path
    output: Path
    prefix: str = ""
    include_docs: bool = True


@dataclass(frozen=True)
class ReleasePackageResult:
    output: Path
    manifest: Path
    sha256: str
    file_count: int
    total_uncompressed_size: int


def _normalize_prefix(prefix: str) -> str:
    prefix = prefix.strip().replace("\\", "/")
    if not prefix:
        return ""
    pure = PurePosixPath(prefix)
    if pure.is_absolute() or ".." in pure.parts:
        raise ValueError(f"Unsafe archive prefix: {prefix!r}")
    return pure.as_posix().rstrip("/") + "/"


def _relative_posix(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _is_icon_build_asset_path(rel: PurePosixPath) -> bool:
    parts = rel.parts
    return len(parts) >= 5 and parts[:3] == ("molecule_editor", "assets", "icons") and "build" in parts[3:]


def _is_clean_relative(relative: str) -> bool:
    rel = PurePosixPath(relative.replace("\\", "/"))
    return bool(rel.parts) and not rel.is_absolute() and ".." not in rel.parts


def should_exclude_runtime_path(relative: str, *, is_dir: bool) -> bool:
    """Return True for cache/build/archive paths that must not enter the ZIP."""

    if not _is_clean_relative(relative):
        return True
    rel = PurePosixPath(relative.replace("\\", "/"))
    if rel.parts[0] in OMITTED_TOP_LEVEL:
        return True
    if any(part in EXCLUDED_DIR_NAMES for part in rel.parts[:-1]) and not _is_icon_build_asset_path(rel):
        return True
    if is_dir and rel.name in EXCLUDED_DIR_NAMES and not _is_icon_build_asset_path(rel):
        return True
    if rel.name in EXCLUDED_FILE_NAMES:
        return True
    if not is_dir and len(rel.parts) == 1 and rel.name == "water.xyz":
        return True
    if not is_dir and rel.suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    return False


def _iter_package_files(root: Path) -> list[Path]:
    package_root = root / PACKAGE_DIR
    if not package_root.is_dir():
        raise FileNotFoundError(f"Missing runtime package directory: {package_root}")

    selected: list[Path] = []
    for current, dirs, files in os.walk(package_root):  # type: ignore[name-defined]
        current_path = Path(current)
        rel_current = _relative_posix(current_path, root)
        kept_dirs: list[str] = []
        for dirname in sorted(dirs):
            rel_dir = f"{rel_current}/{dirname}"
            if not should_exclude_runtime_path(rel_dir, is_dir=True):
                kept_dirs.append(dirname)
        dirs[:] = kept_dirs
        for filename in sorted(files):
            path = current_path / filename
            rel_file = _relative_posix(path, root)
            if not should_exclude_runtime_path(rel_file, is_dir=False):
                selected.append(path)
    return selected


def _required_existing_files(root: Path, relatives: set[str]) -> list[Path]:
    missing = [relative for relative in sorted(relatives) if not (root / relative).is_file()]
    if missing:
        raise FileNotFoundError("Missing release input files: " + ", ".join(missing))
    return [root / relative for relative in sorted(relatives)]


def iter_github_release_files(root: Path, *, include_docs: bool = True) -> list[Path]:
    """Collect the minimal source/runtime files for a GitHub Release asset."""

    root = root.resolve()
    selected = _required_existing_files(root, ROOT_FILES)
    if include_docs:
        selected.extend(_required_existing_files(root, HELP_DOC_FILES))
    selected.extend(_iter_package_files(root))
    native_root = root / NATIVE_SOURCE_DIR
    if native_root.is_dir():
        for path in sorted(native_root.rglob("*")):
            if path.is_file() and not should_exclude_runtime_path(_relative_posix(path, root), is_dir=False):
                selected.append(path)

    deduped: dict[str, Path] = {}
    for path in selected:
        rel = _relative_posix(path, root)
        if should_exclude_runtime_path(rel, is_dir=False):
            continue
        deduped[rel] = path
    return [deduped[key] for key in sorted(deduped)]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_file_to_zip(zf: zipfile.ZipFile, path: Path, arcname: str) -> None:
    info = zipfile.ZipInfo(arcname, FIXED_ZIP_TIMESTAMP)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    zf.writestr(info, path.read_bytes())


def build_github_release_zip(options: ReleasePackageOptions) -> ReleasePackageResult:
    root = options.root.resolve()
    output = options.output.resolve()
    if not root.exists():
        raise FileNotFoundError(root)
    if not root.is_dir():
        raise NotADirectoryError(root)

    if (root / "docs" / "docs_manifest.toml").is_file():
        sync_packaged_docs(root)
    prefix = _normalize_prefix(options.prefix)
    output.parent.mkdir(parents=True, exist_ok=True)
    files = [path for path in iter_github_release_files(root, include_docs=options.include_docs) if path.resolve() != output]
    if not files:
        raise RuntimeError(f"No files selected under {root}")

    total_size = sum(path.stat().st_size for path in files)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            arcname = prefix + _relative_posix(path, root)
            _write_file_to_zip(zf, path, arcname)

    digest = sha256(output)
    manifest_path = output.with_suffix(".manifest.json")
    manifest = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "artifact": output.name,
        "app_version": APP_VERSION_LABEL,
        "sha256": digest,
        "python": sys.version.split()[0],
        # Sidecar manifests may be uploaded with the archive; keep host paths private.
        "root": ".",
        "file_count": len(files),
        "total_uncompressed_size": total_size,
        "archive_prefix": prefix,
        "include_docs": options.include_docs,
        "profile": "github_release_minimal_source_runtime",
        "root_files": sorted(ROOT_FILES),
        "help_docs": sorted(HELP_DOC_FILES) if options.include_docs else [],
        "package_dir": PACKAGE_DIR,
        "omitted_top_level": sorted(OMITTED_TOP_LEVEL),
        "excluded_suffixes": sorted(EXCLUDED_SUFFIXES),
        "note": "Minimal GitHub Release asset: runtime package, launchers, requirements, README, and in-app help docs only.",
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return ReleasePackageResult(
        output=output,
        manifest=manifest_path,
        sha256=digest,
        file_count=len(files),
        total_uncompressed_size=total_size,
    )


def _print_selected_files(root: Path, *, include_docs: bool) -> None:
    files = iter_github_release_files(root, include_docs=include_docs)
    for path in files:
        print(_relative_posix(path, root))
    print(f"selected files: {len(files)}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create a minimal Molevia ZIP asset for GitHub Releases."
    )
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT, help="Project root. Defaults to this repository root.")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output ZIP path. Defaults to dist/Molevia_<version>_github_release.zip",
    )
    parser.add_argument(
        "--prefix",
        default="",
        help="Optional top-level directory inside the ZIP, e.g. Molevia/. Default writes files at archive root.",
    )
    parser.add_argument(
        "--no-docs",
        action="store_true",
        help="Omit docs/ help Markdown. Not recommended because the Help menu uses these files.",
    )
    parser.add_argument("--list", action="store_true", help="List selected files without creating the ZIP.")
    args = parser.parse_args()

    root = args.root.resolve()
    output = args.out.resolve() if args.out else (root / "dist" / f"Molevia_{VERSION_SLUG}_github_release.zip")
    include_docs = not args.no_docs

    if args.list:
        _print_selected_files(root, include_docs=include_docs)
        return

    result = build_github_release_zip(
        ReleasePackageOptions(root=root, output=output, prefix=args.prefix, include_docs=include_docs)
    )
    print(f"artifact: {result.output}")
    print(f"manifest: {result.manifest}")
    print(f"sha256: {result.sha256}")
    print(f"files: {result.file_count}")
    print(f"uncompressed bytes: {result.total_uncompressed_size}")


if __name__ == "__main__":
    main()
