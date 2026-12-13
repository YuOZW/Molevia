from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from molecule_editor.version import APP_VERSION_LABEL, VERSION_SLUG
from tools.sync_packaged_docs import sync_packaged_docs

# GitHub upload artifacts should be source-oriented and small enough to move by hand.
# Keep source, contributor documentation, and lightweight generic samples. Exclude local agent
# configuration, historical evaluation records, and bulk scientific datasets.
EXCLUDED_DIR_NAMES = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".tmp_pytest",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    "build",
    "dist",
    "htmlcov",
    "node_modules",
    ".codex",
    ".agents",
    ".vscode",
    ".idea",
    "benchmark_results",
    "nuitka_build",
}
EXCLUDED_FILE_NAMES = {
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
    "AGENTS.md",
    "import_profile_latest.json",
    "importtime_latest.log",
    "test_results_and_fix_proposals.md",
    "app_settings.local.json",
    ".python-version",
    "responsiveness_events.jsonl",
    "responsiveness_summary.csv",
}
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
    ".pem",
    ".key",
}
DEFAULT_EXCLUDED_TOP_LEVEL_DIRS = {"test_calculation_logs"}
PUBLIC_SAMPLE_FILES = {
    "sample_project/README.md",
    "sample_project/manifest.json",
    "sample_project/crystal/minimal.cif",
    "sample_project/gaussian_gjf/water_remote.gjf",
    "sample_project/lammps/dump.lammpstrj",
    "sample_project/lammps/in.lammps",
    "sample_project/lammps/log.lammps",
    "sample_project/others/water.xyz",
    "sample_project/psi4/water.dat",
    "sample_project/xtb/water.xyz",
    "sample_project/xtb/xtb.log",
}
PUBLIC_SAMPLE_DIRS = {
    "sample_project",
    *(str(PurePosixPath(path).parent) for path in PUBLIC_SAMPLE_FILES),
}
FIXED_ZIP_TIMESTAMP = (2024, 1, 1, 0, 0, 0)


@dataclass(frozen=True)
class PackageOptions:
    root: Path
    output: Path
    include_test_calculation_logs: bool = False
    prefix: str = ""


@dataclass(frozen=True)
class PackageResult:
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


def should_exclude(relative: str, *, is_dir: bool, include_test_calculation_logs: bool = False) -> bool:
    """Return True when a root-relative path should not go into the GitHub ZIP."""

    rel = PurePosixPath(relative.replace("\\", "/"))
    if rel.is_absolute() or ".." in rel.parts:
        return True
    if not rel.parts:
        return False

    if rel.parts[0] == "docs" and len(rel.parts) > 1 and rel.parts[1] == "archive":
        return True
    if rel.parts[0] == "docs" and len(rel.parts) > 1 and rel.parts[1] == "internal":
        return True
    if rel.parts[:3] in {("docs", "releases", "1.2"), ("docs", "releases", "1.3")}:
        return True
    if relative.replace("\\", "/") == "docs/developer/codex.md":
        return True
    if relative.replace("\\", "/") == "tests/test_codex_docs.py":
        return True
    if relative.replace("\\", "/") == "tests/test_beta_1_2_0_repository_hygiene.py":
        return True
    if rel.parts[0] == "sample_project":
        normalized = rel.as_posix()
        if is_dir:
            return normalized not in PUBLIC_SAMPLE_DIRS
        return normalized not in PUBLIC_SAMPLE_FILES

    if rel.parts[0] in DEFAULT_EXCLUDED_TOP_LEVEL_DIRS:
        if not include_test_calculation_logs:
            return True
        if is_dir and len(rel.parts) == 1:
            return False  # Traverse this directory, still filter each descendant.
    if any(part in EXCLUDED_DIR_NAMES for part in rel.parts[:-1]) and not _is_icon_build_asset_path(rel):
        return True
    if is_dir and rel.name in EXCLUDED_DIR_NAMES and not _is_icon_build_asset_path(rel):
        return True
    if rel.name in EXCLUDED_FILE_NAMES:
        return True
    if rel.name.startswith(".env") and rel.name != ".env.example":
        return True
    if len(rel.parts) == 1 and (
        rel.name.startswith("test_calculation_logs")
        or rel.name.startswith("import_profile_latest")
        or rel.name.startswith("importtime_latest")
        or rel.name.startswith("profile_startup")
        or rel.name.startswith("perf_trace")
        or rel.name.startswith("ux_trace")
        or (rel.suffix.lower() == ".log")
    ):
        return True
    if not is_dir and len(rel.parts) == 1 and rel.name == "water.xyz":
        return True
    if not is_dir and rel.suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    return False


def iter_github_upload_files(root: Path, *, include_test_calculation_logs: bool = False) -> list[Path]:
    """Collect source files for a GitHub upload ZIP in deterministic order."""

    root = root.resolve()
    selected: list[Path] = []
    for current, dirs, files in os.walk(root):
        current_path = Path(current)
        rel_current = "." if current_path == root else _relative_posix(current_path, root)
        kept_dirs = []
        for dirname in sorted(dirs):
            directory = current_path / dirname
            if directory.is_symlink() or getattr(directory, "is_junction", lambda: False)():
                continue
            rel_dir = dirname if rel_current == "." else f"{rel_current}/{dirname}"
            if not should_exclude(rel_dir, is_dir=True, include_test_calculation_logs=include_test_calculation_logs):
                kept_dirs.append(dirname)
        dirs[:] = kept_dirs

        for filename in sorted(files):
            path = current_path / filename
            if path.is_symlink():
                continue
            rel_file = _relative_posix(path, root)
            if should_exclude(rel_file, is_dir=False, include_test_calculation_logs=include_test_calculation_logs):
                continue
            selected.append(path)
    return selected


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_file_to_zip(zf: zipfile.ZipFile, path: Path, arcname: str) -> None:
    info = zipfile.ZipInfo(arcname, FIXED_ZIP_TIMESTAMP)
    info.compress_type = zipfile.ZIP_DEFLATED
    # Use a stable, ordinary file mode.  This avoids host-specific permission noise.
    info.external_attr = 0o644 << 16
    info.file_size = path.stat().st_size
    with path.open("rb") as source, zf.open(info, "w") as target:
        shutil.copyfileobj(source, target)


def build_github_upload_zip(options: PackageOptions) -> PackageResult:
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

    files = [path for path in iter_github_upload_files(root, include_test_calculation_logs=options.include_test_calculation_logs) if path.resolve() != output]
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
        "include_test_calculation_logs": options.include_test_calculation_logs,
        "archive_prefix": prefix,
        "excluded_top_level_dirs": sorted([] if options.include_test_calculation_logs else DEFAULT_EXCLUDED_TOP_LEVEL_DIRS),
        "excluded_dir_names": sorted(EXCLUDED_DIR_NAMES),
        "excluded_suffixes": sorted(EXCLUDED_SUFFIXES),
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return PackageResult(
        output=output,
        manifest=manifest_path,
        sha256=digest,
        file_count=len(files),
        total_uncompressed_size=total_size,
    )


def _print_selected_files(root: Path, *, include_test_calculation_logs: bool) -> None:
    files = iter_github_upload_files(root, include_test_calculation_logs=include_test_calculation_logs)
    for path in files:
        print(_relative_posix(path, root))
    print(f"selected files: {len(files)}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create a compact Molevia source ZIP suitable for manual GitHub upload or release assets."
    )
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT, help="Project root. Defaults to this repository root.")
    parser.add_argument("--out", type=Path, default=None, help="Output ZIP path. Defaults to dist/Molevia_<version>_github_upload.zip")
    parser.add_argument(
        "--include-test-calculation-logs",
        action="store_true",
        help="Include the large test_calculation_logs directory. It is excluded by default.",
    )
    parser.add_argument(
        "--prefix",
        default="",
        help="Optional top-level directory name inside the ZIP, e.g. Molevia/. Default writes files at archive root.",
    )
    parser.add_argument("--list", action="store_true", help="List selected files without creating the ZIP.")
    args = parser.parse_args()

    root = args.root.resolve()
    output = args.out.resolve() if args.out else (root / "dist" / f"Molevia_{VERSION_SLUG}_github_upload.zip")

    if args.list:
        _print_selected_files(root, include_test_calculation_logs=args.include_test_calculation_logs)
        return

    result = build_github_upload_zip(
        PackageOptions(root=root, output=output, include_test_calculation_logs=args.include_test_calculation_logs, prefix=args.prefix)
    )
    print(f"artifact: {result.output}")
    print(f"manifest: {result.manifest}")
    print(f"sha256: {result.sha256}")
    print(f"files: {result.file_count}")
    print(f"uncompressed bytes: {result.total_uncompressed_size}")


if __name__ == "__main__":
    main()
