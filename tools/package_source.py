from __future__ import annotations

import argparse
import os
import zipfile
from pathlib import Path

ALWAYS_EXCLUDED_DIRS = {
    "__pycache__",
    ".git",
    ".pytest_cache",
    ".tmp_pytest",
    ".mypy_cache",
    ".ruff_cache",
    "test_calculation_logs",
    ".codex",
    ".agents",
    ".vscode",
    ".idea",
    ".venv",
    "venv",
    "env",
}
ROOT_EXCLUDED_DIRS = {
    "build",
    "dist",
    ".eggs",
    "molevia.egg-info",
    "benchmark_results",
    "nuitka_build",
}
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
    *(str(Path(path).parent).replace("\\", "/") for path in PUBLIC_SAMPLE_FILES),
}
EXCLUDED_ROOT_FILES = {
    "AGENTS.md",
    "import_profile_latest.json",
    "importtime_latest.log",
    "test_results_and_fix_proposals.md",
    ".python-version",
    "water.xyz",
}
# Backward-compatible aggregate used by older docs/tests.  Filtering logic below
# distinguishes root-level build artifacts from legitimate source asset folders
# such as molecule_editor/assets/icons/light/build.
EXCLUDED_DIRS = ALWAYS_EXCLUDED_DIRS | ROOT_EXCLUDED_DIRS
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".so", ".pyd", ".dll", ".dylib"}
EXCLUDED_ROOT_FILE_PREFIXES: tuple[str, ...] = ()


def _should_exclude_dir(root: Path, current: Path, name: str) -> bool:
    if name in ALWAYS_EXCLUDED_DIRS:
        return True
    relative = (current / name).resolve().relative_to(root.resolve()).as_posix()
    if relative == "docs/archive" or relative.startswith("docs/archive/"):
        return True
    if relative == "docs/internal" or relative.startswith("docs/internal/"):
        return True
    if relative in {"docs/releases/1.2", "docs/releases/1.3"} or relative.startswith(("docs/releases/1.2/", "docs/releases/1.3/")):
        return True
    if relative.startswith("sample_project/") and relative not in PUBLIC_SAMPLE_DIRS:
        return True
    if current.resolve() == root.resolve() and name in ROOT_EXCLUDED_DIRS:
        return True
    return False


def iter_files(root: Path):
    root = root.resolve()
    for current, dirs, files in os.walk(root):
        cur = Path(current)
        dirs[:] = [d for d in dirs if not _should_exclude_dir(root, cur, d)]
        for name in files:
            path = cur / name
            relative = path.relative_to(root).as_posix()
            if (cur == root and (name in EXCLUDED_ROOT_FILES or name.startswith("test_calculation_logs"))) or name == "app_settings.local.json":
                continue
            if relative in {
                "docs/developer/codex.md",
                "tests/test_codex_docs.py",
                "tests/test_beta_1_2_0_repository_hygiene.py",
            }:
                continue
            if cur == root and (
                name.startswith(("profile_startup", "perf_trace", "ux_trace"))
                or (name.startswith("molevia_") and "_trace" in name)
                or path.suffix.lower() == ".log"
            ):
                continue
            if relative.startswith("sample_project/") and relative not in PUBLIC_SAMPLE_FILES:
                continue
            if name.startswith(".env") and name != ".env.example":
                continue
            if name.endswith((".pem", ".key")):
                continue
            if path.suffix in EXCLUDED_SUFFIXES:
                continue
            if cur == root and any(name.startswith(prefix) for prefix in EXCLUDED_ROOT_FILE_PREFIXES):
                continue
            yield path


def main() -> None:
    parser = argparse.ArgumentParser(description="Package Molevia source without Python cache files.")
    parser.add_argument("output", type=Path)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    root = args.root.resolve()
    with zipfile.ZipFile(args.output, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in iter_files(root):
            zf.write(path, path.relative_to(root))


if __name__ == "__main__":
    main()
