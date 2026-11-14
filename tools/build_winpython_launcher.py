from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT_ROOT / "launcher" / "windows" / "MoleviaLauncher.cpp"
ICON = PROJECT_ROOT / "molecule_editor" / "assets" / "molevia_icon_light_noframe.ico"
RESOURCE_ID = 1


def _print_command(args: list[str]) -> None:
    print("$ " + subprocess.list2cmdline(args))


def _which(name: str, env: dict[str, str]) -> str | None:
    path = env.get("PATH") or env.get("Path") or ""
    return shutil.which(name, path=path)


def _vswhere_candidates() -> list[Path]:
    candidates: list[Path] = []
    for key in ("ProgramFiles(x86)", "ProgramFiles"):
        base = os.environ.get(key)
        if base:
            candidates.append(Path(base) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe")
    return candidates


def _find_vcvars64() -> Path | None:
    explicit = os.environ.get("MOLEVIA_VCVARS64")
    if explicit:
        path = Path(explicit)
        if path.is_file():
            return path

    for vswhere in _vswhere_candidates():
        if not vswhere.is_file():
            continue
        result = subprocess.run(
            [
                str(vswhere),
                "-latest",
                "-products",
                "*",
                "-requires",
                "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                "-property",
                "installationPath",
            ],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        install = result.stdout.strip()
        if result.returncode == 0 and install:
            candidate = Path(install) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
            if candidate.is_file():
                return candidate

    roots = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")]
    editions = ("Community", "BuildTools", "Professional", "Enterprise")
    for root in filter(None, roots):
        for edition in editions:
            candidate = Path(root) / "Microsoft Visual Studio" / "2022" / edition / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
            if candidate.is_file():
                return candidate
    return None


def _parse_set_output(text: str) -> dict[str, str]:
    env: dict[str, str] = {}
    for line in text.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key:
            env[key] = value
    return env


def _load_msvc_environment(vcvars64: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["MOLEVIA_VCVARS64"] = str(vcvars64)
    with tempfile.TemporaryDirectory(prefix="molevia_msvc_env_") as tmp:
        script = Path(tmp) / "capture_msvc_env.cmd"
        script.write_text(
            '@echo off\r\n'
            'call "%MOLEVIA_VCVARS64%" >nul\r\n'
            'if errorlevel 1 exit /b %errorlevel%\r\n'
            'set\r\n',
            encoding="utf-8",
        )
        command = ["cmd.exe", "/d", "/q", "/c", str(script)]
        _print_command(command)
        result = subprocess.run(
            command,
            env=env,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    if result.returncode != 0:
        if result.stdout:
            print(result.stdout, end="")
        if result.stderr:
            print(result.stderr, end="", file=sys.stderr)
        raise SystemExit(f"Molevia could not initialize the MSVC environment (exit code {result.returncode}).")
    captured = _parse_set_output(result.stdout)
    if not captured:
        raise SystemExit("Molevia could not read the MSVC environment produced by vcvars64.bat.")
    return captured


def _compiler_environment() -> tuple[dict[str, str], str, str]:
    env = os.environ.copy()
    cl = _which("cl.exe", env)
    rc = _which("rc.exe", env)
    if cl and rc:
        return env, cl, rc

    vcvars64 = _find_vcvars64()
    if vcvars64 is None:
        raise SystemExit(
            "Molevia launcher build requires the MSVC x64 C++ toolset and Windows SDK. "
            "Install Visual Studio Build Tools (Desktop development with C++) or run from a configured developer prompt."
        )
    print(f"[Molevia Launcher] Loading MSVC environment: {vcvars64}")
    env = _load_msvc_environment(vcvars64)
    cl = _which("cl.exe", env)
    rc = _which("rc.exe", env)
    if not cl:
        raise SystemExit("Molevia launcher build could not locate cl.exe after vcvars64.bat initialization.")
    if not rc:
        raise SystemExit("Molevia launcher build could not locate rc.exe from the Windows SDK after vcvars64.bat initialization.")
    return env, cl, rc


def _run(args: list[str], *, cwd: Path, env: dict[str, str]) -> None:
    _print_command(args)
    subprocess.run(args, cwd=str(cwd), env=env, check=True)


def build_launcher(output: Path) -> Path:
    if sys.platform != "win32":
        raise SystemExit("Molevia.exe can only be built on Windows.")
    if not SOURCE.is_file():
        raise SystemExit(f"Missing launcher source: {SOURCE}")
    if not ICON.is_file():
        raise SystemExit(f"Missing Molevia icon: {ICON}")

    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    env, cl, rc = _compiler_environment()

    with tempfile.TemporaryDirectory(prefix="molevia_launcher_") as tmp:
        build_dir = Path(tmp)
        local_icon = build_dir / "Molevia.ico"
        resource_script = build_dir / "MoleviaLauncher.rc"
        resource_object = build_dir / "MoleviaLauncher.res"
        shutil.copy2(ICON, local_icon)
        resource_script.write_text(f'{RESOURCE_ID} ICON "Molevia.ico"\r\n', encoding="ascii")

        _run(
            [rc, "/nologo", f"/fo{resource_object}", str(resource_script)],
            cwd=build_dir,
            env=env,
        )
        _run(
            [
                cl,
                "/nologo",
                "/O2",
                "/MT",
                "/std:c++17",
                "/DUNICODE",
                "/D_UNICODE",
                str(SOURCE),
                str(resource_object),
                "/link",
                "/SUBSYSTEM:WINDOWS",
                "user32.lib",
                "shell32.lib",
                f"/OUT:{output}",
            ],
            cwd=PROJECT_ROOT,
            env=env,
        )

    if not output.is_file() or output.stat().st_size < 1024:
        raise SystemExit(f"Molevia launcher build did not produce a valid executable: {output}")
    if output.read_bytes()[:2] != b"MZ":
        raise SystemExit(f"Molevia launcher output is not a PE executable: {output}")
    print(f"[Molevia Launcher] Built: {output}")
    return output


def _default_output() -> Path:
    return PROJECT_ROOT / "build" / "launcher" / "Molevia.exe"


def _install_target() -> Path:
    python_dir = Path(sys.executable).resolve().parent
    if python_dir.name.lower() == "python":
        return python_dir.parent / "Molevia.exe"
    return python_dir / "Scripts" / "Molevia.exe"


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the native Windows Molevia launcher.")
    parser.add_argument("--output", type=Path, default=_default_output())
    parser.add_argument("--install", action="store_true", help="Also copy Molevia.exe to a convenient portable-Python root.")
    parser.add_argument("--check", action="store_true", help="Validate launcher source/icon inputs without compiling on non-Windows.")
    args = parser.parse_args()

    if not SOURCE.is_file() or not ICON.is_file():
        raise SystemExit("Molevia launcher source or icon is missing.")
    if args.check and sys.platform != "win32":
        print(f"launcher source OK: {SOURCE}")
        print(f"launcher icon OK: {ICON}")
        return

    built = build_launcher(args.output)
    if args.install:
        target = _install_target()
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(built, target)
        print(f"[Molevia Launcher] Installed: {target}")


if __name__ == "__main__":
    main()
