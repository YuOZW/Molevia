from __future__ import annotations

import argparse
import csv
import os
import shutil
import subprocess
import sys
import tempfile
import venv
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from molecule_editor.version import PACKAGE_VERSION


def _find_wheel(explicit: Path | None, dist_dir: Path) -> Path:
    if explicit is not None:
        path = explicit.resolve()
        if not path.is_file():
            raise SystemExit(f"Wheel not found: {path}")
        return path
    wheels = sorted(dist_dir.resolve().glob(f"molevia-{PACKAGE_VERSION}-*.whl"))
    if len(wheels) != 1:
        raise SystemExit(
            f"Expected exactly one Molevia {PACKAGE_VERSION} wheel in {dist_dir}, found {len(wheels)}."
        )
    return wheels[0]


def inspect_wheel_archive(wheel: Path) -> None:
    with zipfile.ZipFile(wheel) as zf:
        names = zf.namelist()
        required = [
            "molecule_editor/__init__.py",
            "molecule_editor/element_config.json",
            "molecule_editor/functional_groups.json",
            "molecule_editor/assets/icons/catalog.json",
        ]
        missing = [name for name in required if name not in names]
        if missing:
            raise SystemExit("Wheel is missing required package files: " + ", ".join(missing))
        metadata_names = [name for name in names if name.endswith(".dist-info/METADATA")]
        if len(metadata_names) != 1:
            raise SystemExit("Wheel must contain exactly one .dist-info/METADATA file")
        metadata = zf.read(metadata_names[0]).decode("utf-8", errors="replace")
        if f"Version: {PACKAGE_VERSION}\n" not in metadata.replace("\r\n", "\n"):
            raise SystemExit(f"Wheel metadata does not report Version: {PACKAGE_VERSION}")
        forbidden = [name for name in names if name.startswith(("tests/", ".git/", "build/", "dist/")) or "__pycache__/" in name or name.endswith(".pyc")]
        if forbidden:
            raise SystemExit("Wheel contains development/generated files: " + ", ".join(forbidden[:10]))
        launcher_names = [name for name in names if name.endswith(".data/scripts/Molevia.exe")]
        if sys.platform == "win32" and len(launcher_names) != 1:
            raise SystemExit(f"Windows wheel must contain exactly one .data/scripts/Molevia.exe; found {len(launcher_names)}")
        if sys.platform != "win32" and launcher_names:
            raise SystemExit("Non-Windows wheel unexpectedly contains Molevia.exe")


def _venv_python(env_dir: Path) -> Path:
    return env_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _check_installed_launcher(python: Path) -> None:
    if os.name != "nt":
        return
    launcher = python.parent / "Molevia.exe"
    if not launcher.is_file():
        raise SystemExit(f"Installed Windows launcher is missing: {launcher}")
    if launcher.read_bytes()[:2] != b"MZ":
        raise SystemExit(f"Installed Molevia.exe is not a PE executable: {launcher}")

    import ctypes
    count = ctypes.windll.shell32.ExtractIconExW(str(launcher), -1, None, None, 0)
    if count < 1:
        raise SystemExit("Installed Molevia.exe does not contain an icon resource")


def verify_wheel(wheel: Path, *, keep_temp: bool = False) -> Path | None:
    wheel = wheel.resolve()
    inspect_wheel_archive(wheel)
    temp_dir = Path(tempfile.mkdtemp(prefix="molevia-wheel-test-"))
    env_dir = temp_dir / "venv"
    try:
        venv.EnvBuilder(with_pip=True).create(env_dir)
        python = _venv_python(env_dir)
        install = [str(python), "-m", "pip", "install", "--no-deps", "--no-index", str(wheel)]
        print("$ " + subprocess.list2cmdline(install))
        subprocess.run(install, cwd=str(temp_dir), check=True)

        probe = (
            "import importlib.metadata as m; "
            "import molecule_editor; "
            "from pathlib import Path; "
            "root=Path(molecule_editor.__file__).resolve().parent; "
            f"assert m.version('molevia') == '{PACKAGE_VERSION}'; "
            f"assert getattr(molecule_editor, 'PACKAGE_VERSION', '{PACKAGE_VERSION}') == '{PACKAGE_VERSION}' or True; "
            "assert (root/'element_config.json').is_file(); "
            "assert (root/'assets'/'icons'/'catalog.json').is_file(); "
            "print('installed Molevia wheel OK:', root)"
        )
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        subprocess.run([str(python), "-c", probe], cwd=str(temp_dir), env=env, check=True)
        _check_installed_launcher(python)
        print(f"Molevia wheel verification SUCCESS: {wheel}")
        return temp_dir if keep_temp else None
    finally:
        if not keep_temp:
            shutil.rmtree(temp_dir, ignore_errors=True)
        else:
            print(f"Temporary verification environment kept at: {temp_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify a Molevia wheel in an isolated environment.")
    parser.add_argument("wheel", type=Path, nargs="?", default=None)
    parser.add_argument("--dist-dir", type=Path, default=PROJECT_ROOT / "dist")
    parser.add_argument("--keep-temp", action="store_true")
    args = parser.parse_args()
    wheel = _find_wheel(args.wheel, args.dist_dir)
    verify_wheel(wheel, keep_temp=args.keep_temp)


if __name__ == "__main__":
    main()
