from __future__ import annotations

"""Distribution and local packaging helpers for Molevia.

The functions in this module are deliberately side-effect free: they build a
plan that command-line tools can print, test, or execute selectively.  This
keeps Windows packaging optional and avoids adding PyInstaller or installer
frameworks as runtime dependencies.
"""

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable, Sequence


@dataclass(frozen=True)
class DistributionStep:
    name: str
    command: tuple[str, ...] = ()
    description: str = ""
    optional: bool = False

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class WindowsDistributionPlan:
    project_root: str
    output_dir: str
    python_executable: str = "python"
    winpython_root: str = ""
    include_xtb_vendor: bool = False
    create_shortcuts: bool = False
    steps: tuple[DistributionStep, ...] = field(default_factory=tuple)
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    def powershell_script(self) -> str:
        lines = [
            "# Molevia optional Windows packaging plan",
            "$ErrorActionPreference = 'Stop'",
            f"Set-Location -LiteralPath {quote_powershell(self.project_root)}",
        ]
        for step in self.steps:
            if not step.command:
                lines.append(f"# {step.name}: {step.description}")
                continue
            prefix = "# optional: " if step.optional else ""
            lines.append(f"# {prefix}{step.name}: {step.description}".rstrip())
            lines.append(" ".join(quote_powershell(part) for part in step.command))
        if self.warnings:
            lines.append("# Warnings")
            lines.extend(f"# - {warning}" for warning in self.warnings)
        return "\n".join(lines) + "\n"


def quote_powershell(value: str) -> str:
    text = str(value)
    if not text:
        return "''"
    if all(ch.isalnum() or ch in "_-./:\\" for ch in text):
        return text
    return "'" + text.replace("'", "''") + "'"


def _rel(root: Path, path: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except Exception:
        return str(path)


def build_windows_distribution_plan(
    project_root: str | Path,
    output_dir: str | Path,
    *,
    python_executable: str = "python",
    winpython_root: str | Path | None = None,
    include_xtb_vendor: bool = False,
    create_shortcuts: bool = False,
) -> WindowsDistributionPlan:
    root = Path(project_root).resolve()
    out = Path(output_dir).resolve()
    winpython_text = str(Path(winpython_root).resolve()) if winpython_root else ""

    warnings: list[str] = []
    if not (root / "main.py").exists():
        warnings.append("main.py was not found; check that --root points to the Molevia source tree.")
    if include_xtb_vendor:
        warnings.append("xTB binaries are not bundled by Molevia; place vendor binaries next to the package only when their license permits it.")

    steps = [
        DistributionStep(
            "Validate source tree",
            (python_executable, "tools/build_release.py", "--check-only"),
            "Verify required files, docs, and architecture guardrails.",
        ),
        DistributionStep(
            "Install locked dependencies",
            (python_executable, "-m", "pip", "install", "-r", "requirements-lock-win.txt"),
            "Install runtime dependencies into the selected Python/WinPython environment.",
        ),
        DistributionStep(
            "Run smoke checks",
            (python_executable, "tools/smoke_check.py"),
            "Exercise import and lightweight parser/rendering setup checks.",
        ),
        DistributionStep(
            "Run static checks",
            (python_executable, "tools/static_name_check.py", "molecule_editor"),
            "Catch undefined names before packaging.",
        ),
        DistributionStep(
            "Build source release",
            (python_executable, "tools/build_release.py", "--out", str(out / "Molevia_source.zip")),
            "Create the source ZIP and manifest.",
        ),
        DistributionStep(
            "Write launch script",
            (),
            "Create a small run_molevia.bat that invokes python main.py from the packaged folder and forwards file paths from double-click launches.",
        ),
    ]
    if winpython_text:
        steps.append(
            DistributionStep(
                "Record WinPython location",
                (),
                f"Use WinPython at {winpython_text}; keep the source tree outside the Python install directory.",
                optional=True,
            )
        )
    if include_xtb_vendor:
        steps.append(
            DistributionStep(
                "Copy optional xTB vendor folder",
                (),
                "Copy xTB into vendor/xtb and set the xTB command path in Preferences.",
                optional=True,
            )
        )
    if create_shortcuts:
        steps.append(
            DistributionStep(
                "Create desktop shortcut",
                (),
                "Create a user-level shortcut to run_molevia.bat with the Molevia icon.",
                optional=True,
            )
        )
    return WindowsDistributionPlan(
        project_root=str(root),
        output_dir=str(out),
        python_executable=python_executable,
        winpython_root=winpython_text,
        include_xtb_vendor=include_xtb_vendor,
        create_shortcuts=create_shortcuts,
        steps=tuple(steps),
        warnings=tuple(warnings),
    )


def write_windows_launcher(
    package_dir: str | Path,
    *,
    python_executable: str = "python",
    project_root: str | Path | None = None,
) -> str:
    """Return the contents of a conservative Windows launcher batch file.

    When the launcher is written next to ``main.py``, ``project_root`` may be
    omitted.  Packaging tools that place the launcher under ``dist/windows``
    should pass ``project_root`` so launcher-based double-click launches still
    run from the actual Molevia root.
    """

    del package_dir
    working_dir = str(Path(project_root).resolve()) if project_root is not None else "%~dp0"
    return "\r\n".join(
        [
            "@echo off",
            "setlocal",
            f'cd /d "{working_dir}"',
            f'"{python_executable}" main.py %*',
            "endlocal",
            "",
        ]
    )
