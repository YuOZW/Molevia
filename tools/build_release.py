from __future__ import annotations

import argparse
import compileall
import hashlib
import json
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from molecule_editor.version import APP_VERSION_LABEL, VERSION_SLUG
from molecule_editor.core.docs_manifest import required_release_paths, runtime_help_paths
from tools.package_source import iter_files
from tools.sync_packaged_docs import sync_packaged_docs
from tools.check_docs import audit as audit_docs

REQUIRED_RELEASE_FILES = [
    "main.py",
    "README.md",
    "LICENSE",
    "requirements.txt",
    "requirements-lock-win.txt",
    "requirements-dev.txt",
    "requirements-dev-lock-win.txt",
    "pyproject.toml",
    "MANIFEST.in",
    "setup.py",
    "tools/smoke_check.py",
    "tools/static_name_check.py",
    "tools/gui_refactor_check.py",
    "tools/package_windows.py",
    "tools/make_github_upload_zip.py",
    "tools/make_github_release_zip.py",
    "tools/bump_version.py",
    "tools/build_pypi_package.py",
    "tools/build_wheel.py",
    "tools/verify_wheel.py",
    "tools/build_winpython_launcher.py",
    "launcher/windows/MoleviaLauncher.cpp",
    "tools/check_docs.py",
    "tools/sync_packaged_docs.py",
    "docs/docs_manifest.toml",
    "sample_project/manifest.json",
    "tools/check_native_acceleration.py",
    "tools/benchmark_mo_pipeline.py",
    "native/bindings.cpp",
    "native/native_common.hpp",
    "native/native_info.cpp",
    "native/esp_kernels.cpp",
    "native/gto_kernels.cpp",
    "native/crystal_graph_kernels.cpp",
    "native/molecule_bond_kernels.cpp",
    "native/bond_geometry_kernels.cpp",
    "native/crystal_symmetry_kernels.cpp",
    "native/crystal_contact_kernels.cpp",
    "native/quick_clean_kernels.cpp",
    "tools/generate_synthetic_fixtures.py",
    "tools/profile_startup_imports.py",
    "tools/profile_startup_boot.py",
    "tools/profile_startup_suite.py",
    "tools/check_startup_profile_regression.py",
    "tools/check_startup_plan_completion.py",
    "tools/startup_plan_completion_targets_1_2_28.json",
    "tools/startup_performance_thresholds.json",
    "tools/startup_profile_suite_cases.json",
]

def required_release_docs(root: Path) -> list[str]:
    return [f"docs/{relative}" for relative in required_release_paths(root)]


ARCHITECTURE_LINE_TARGETS = {
    "molecule_editor/gui/main_window.py": 2800,
    "molecule_editor/gui/calculation_setup_dialog.py": 800,
    "molecule_editor/gui/main_window_calculation_browser.py": 750,
    "molecule_editor/gui/main_window_crystal_actions.py": 750,
    "molecule_editor/gui/structure_builder.py": 1500,
    "molecule_editor/gui/molecule_view.py": 1600,
    "molecule_editor/core/gaussian_log.py": 1800,
    "molecule_editor/core/geometry_cleaner.py": 1120,
    "molecule_editor/crystal/packing.py": 1050,
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run_step(cmd: list[str], cwd: Path) -> None:
    print("$ " + " ".join(cmd))
    subprocess.run(cmd, cwd=str(cwd), check=True)


def validate_release_tree(root: Path) -> None:
    required_docs = required_release_docs(root)
    missing = [rel for rel in REQUIRED_RELEASE_FILES + required_docs if not (root / rel).exists()]
    if missing:
        raise SystemExit("Missing release files: " + ", ".join(missing))

    oversized: list[str] = []
    for rel, limit in ARCHITECTURE_LINE_TARGETS.items():
        path = root / rel
        if not path.exists():
            missing.append(rel)
            continue
        count = len(path.read_text(encoding="utf-8").splitlines())
        if count > int(limit):
            oversized.append(f"{rel}={count}>{limit}")
    if oversized:
        raise SystemExit("Architecture line targets exceeded: " + ", ".join(oversized))

    doc_errors = audit_docs(root)
    if doc_errors:
        raise SystemExit("Documentation audit failed: " + "; ".join(doc_errors))


def package_source(root: Path, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in iter_files(root):
            if path.resolve() == output.resolve():
                continue
            zf.write(path, path.relative_to(root))


def write_manifest(root: Path, artifact: Path, *, checks_run: list[str]) -> Path:
    source_files = [path for path in iter_files(root) if path.is_file()]
    line_counts = {
        rel: len((root / rel).read_text(encoding="utf-8").splitlines())
        for rel in ARCHITECTURE_LINE_TARGETS
        if (root / rel).exists()
    }
    manifest = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "artifact": artifact.name,
        "app_version": APP_VERSION_LABEL,
        "sha256": sha256(artifact),
        "python": sys.version.split()[0],
        "profile": "source_release",
        "checks_run": list(checks_run),
        "source_file_count": len(source_files),
        "required_files": REQUIRED_RELEASE_FILES,
        "required_docs": required_release_docs(root),
        "runtime_help_count": len(runtime_help_paths(root)),
        "architecture_line_targets": ARCHITECTURE_LINE_TARGETS,
        "architecture_line_counts": line_counts,
        "optional_dependencies_policy": "No new required runtime dependencies; GUI smoke tests skip when PySide6/VTK are absent.",
    }
    path = artifact.with_suffix(".manifest.json")
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a reproducible Molevia source release artifact.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--out", type=Path, default=None, help="Output zip path. Defaults to dist/Molevia_source.zip")
    parser.add_argument("--skip-tests", action="store_true", help="Package without running smoke/pytest checks")
    parser.add_argument("--check-only", action="store_true", help="Validate release inputs and print the artifact path without creating a zip")
    parser.add_argument("--startup-profile-summary", type=Path, help="Current startup suite summary JSON to check before release.")
    parser.add_argument("--startup-profile-baseline", type=Path, help="Baseline startup suite summary JSON.")
    parser.add_argument("--startup-performance-thresholds", type=Path, default=Path("tools/startup_performance_thresholds.json"))
    args = parser.parse_args()

    root = args.root.resolve()
    sync_packaged_docs(root)
    output = args.out.resolve() if args.out is not None else (root / "dist" / f"Molevia_{VERSION_SLUG}_source.zip")
    validate_release_tree(root)
    if bool(args.startup_profile_summary) != bool(args.startup_profile_baseline):
        raise SystemExit("--startup-profile-summary and --startup-profile-baseline must be supplied together")
    if args.startup_profile_summary is not None:
        run_step(
            [
                sys.executable,
                "tools/check_startup_profile_regression.py",
    "tools/check_startup_plan_completion.py",
    "tools/startup_plan_completion_targets_1_2_28.json",
                "--current", str(args.startup_profile_summary.resolve()),
                "--baseline", str(args.startup_profile_baseline.resolve()),
                "--thresholds", str((root / args.startup_performance_thresholds).resolve() if not args.startup_performance_thresholds.is_absolute() else args.startup_performance_thresholds),
            ],
            cwd=root,
        )

    if args.check_only:
        print(f"release tree OK: {root}")
        print(f"default artifact: {output}")
        return

    checks_run: list[str] = ["release_tree_validation", "documentation_audit", "runtime_help_sync"]
    if not args.skip_tests:
        ok = compileall.compile_dir(str(root / "molecule_editor"), quiet=1)
        ok = compileall.compile_file(str(root / "main.py"), quiet=1) and ok
        if not ok:
            raise SystemExit("compileall failed")
        run_step([sys.executable, "tools/smoke_check.py"], cwd=root)
        run_step([sys.executable, "tools/static_name_check.py", "molecule_editor"], cwd=root)
        run_step([sys.executable, "tools/gui_refactor_check.py", "molecule_editor"], cwd=root)
        run_step([sys.executable, "-m", "pytest", "-q"], cwd=root)
        checks_run.extend([
            "compileall",
            "tools/smoke_check.py",
            "tools/static_name_check.py",
            "tools/gui_refactor_check.py",
            "pytest",
        ])

    package_source(root, output)
    manifest = write_manifest(root, output, checks_run=checks_run)
    print(f"artifact: {output}")
    print(f"manifest: {manifest}")
    print(f"sha256: {sha256(output)}")


if __name__ == "__main__":
    main()
