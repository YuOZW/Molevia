from __future__ import annotations

import argparse
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from molecule_editor.version import PACKAGE_VERSION
from tools.build_pypi_package import validate_pypi_metadata
from tools.sync_packaged_docs import sync_packaged_docs


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _remove_generated(path: Path, root: Path) -> None:
    if not path.exists():
        return
    if not _inside(path, root):
        raise SystemExit(f"Refusing to remove generated path outside repository: {path}")
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


def _require_build_package() -> None:
    if importlib.util.find_spec("build.__main__") is None:
        raise SystemExit(
            "ERROR: Python package 'build' is required.\n"
            "Install it with:\n"
            f"    {sys.executable} -m pip install build"
        )


def build_wheel(root: Path, out_dir: Path, *, clean: bool = False) -> Path:
    root = root.resolve()
    out_dir = out_dir.resolve()
    _require_build_package()
    sync_packaged_docs(root)
    validate_pypi_metadata(root)

    if clean:
        _remove_generated(root / "build", root)
        if _inside(out_dir, root):
            out_dir.mkdir(parents=True, exist_ok=True)
            for wheel in out_dir.glob("molevia-*.whl"):
                _remove_generated(wheel, root)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"[Molevia Release] Repository: {root}")
    print(f"[Molevia Release] Version: {PACKAGE_VERSION}")
    print("[Molevia Release] Building wheel...")
    command = [
        sys.executable,
        "-m",
        "build",
        "--wheel",
        "--outdir",
        str(out_dir),
        str(root),
    ]
    print("$ " + subprocess.list2cmdline(command))
    try:
        subprocess.run(command, cwd=str(root), check=True)
    except subprocess.CalledProcessError as exc:
        raise SystemExit(
            "Molevia wheel build failed.\n\n"
            f"Command: {subprocess.list2cmdline(command)}\n"
            f"Exit code: {exc.returncode}\n\n"
            "Check the build output above."
        ) from exc

    wheels = sorted(out_dir.glob(f"molevia-{PACKAGE_VERSION}-*.whl"))
    if len(wheels) != 1:
        raise SystemExit(
            f"Expected exactly one Molevia {PACKAGE_VERSION} wheel in {out_dir}, found {len(wheels)}."
        )
    print(f"[Molevia Release] Wheel created:\n  {wheels[0]}")
    print("[Molevia Release] SUCCESS")
    return wheels[0]


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the current Molevia wheel with PEP 517.")
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "dist")
    parser.add_argument("--clean", action="store_true")
    args = parser.parse_args()
    build_wheel(args.root, args.output_dir, clean=args.clean)


if __name__ == "__main__":
    main()
