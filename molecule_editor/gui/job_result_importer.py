from __future__ import annotations

"""Helpers for turning downloaded job files into Molevia-openable paths.

The plan is intentionally conservative: huge trajectory/cube files are kept in
``loadable_files`` but flagged so the GUI can ask before opening them.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from molecule_editor.core.program_registry import normalize_program_id

LOADABLE_RESULT_SUFFIXES = {
    ".xyz",
    ".log",
    ".out",
    ".fchk",
    ".fch",
    ".cube",
    ".cub",
    ".sdf",
    ".mol",
    ".gjf",
    ".com",
    ".dat",
    ".dump",
    ".lammpstrj",
}

PROGRAM_PREFERRED_SUFFIXES = {
    "gaussian": [".log", ".fchk", ".fch", ".cube", ".cub", ".out"],
    "xtb": [".xyz", ".log", ".out", ".dat"],
    "psi4": [".out", ".dat", ".log", ".fchk", ".cube", ".cub"],
    "lammps": [".lammpstrj", ".dump", ".log", ".out"],
}
PREFERRED_RESULT_SUFFIXES = [".log", ".out", ".fchk", ".fch", ".cube", ".cub", ".xyz", ".lammpstrj", ".dump"]
SIDE_CAR_SUFFIXES = {".chk", ".wbo", ".charges", ".err", ".json", ".slurm", ".pbs"}
DEFAULT_AUTO_OPEN_LIMIT_BYTES = 50 * 1024 * 1024


@dataclass(frozen=True)
class JobResultImportPlan:
    all_files: tuple[str, ...]
    loadable_files: tuple[str, ...]
    preferred_file: str = ""
    program_id: str = ""
    sidecar_files: tuple[str, ...] = ()
    large_files: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def has_loadable_files(self) -> bool:
        return bool(self.loadable_files)

    @property
    def requires_confirmation(self) -> bool:
        return bool(self.large_files or self.warnings)


def loadable_result_files(paths: Iterable[str | Path]) -> list[str]:
    result: list[str] = []
    for item in paths:
        path = Path(item)
        if path.suffix.lower() in LOADABLE_RESULT_SUFFIXES and str(path) not in result:
            result.append(str(path))
    return result


def sidecar_result_files(paths: Iterable[str | Path]) -> list[str]:
    result: list[str] = []
    for item in paths:
        path = Path(item)
        if path.suffix.lower() in SIDE_CAR_SUFFIXES and str(path) not in result:
            result.append(str(path))
    return result


def preferred_result_file(paths: Iterable[str | Path], *, program_id: str = "") -> str:
    loadable = loadable_result_files(paths)
    by_suffix: dict[str, list[str]] = {}
    for path in loadable:
        by_suffix.setdefault(Path(path).suffix.lower(), []).append(path)
    order = PROGRAM_PREFERRED_SUFFIXES.get(normalize_program_id(program_id), PREFERRED_RESULT_SUFFIXES)
    for suffix in order:
        if suffix in by_suffix:
            # Prefer files whose basename looks like a primary result when possible.
            candidates = sorted(by_suffix[suffix], key=lambda p: ("xtbopt" not in Path(p).stem.lower(), len(Path(p).name)))
            return candidates[0]
    return loadable[0] if loadable else ""


def large_result_files(paths: Iterable[str | Path], *, max_auto_open_bytes: int = DEFAULT_AUTO_OPEN_LIMIT_BYTES) -> list[str]:
    result: list[str] = []
    for item in paths:
        path = Path(item)
        try:
            if path.exists() and path.stat().st_size > max_auto_open_bytes:
                result.append(str(path))
        except OSError:
            continue
    return result


def make_import_plan(paths: Iterable[str | Path], *, program_id: str = "", max_auto_open_bytes: int = DEFAULT_AUTO_OPEN_LIMIT_BYTES) -> JobResultImportPlan:
    program_id = normalize_program_id(program_id) if program_id else ""
    all_files = tuple(str(Path(path)) for path in paths)
    loadable = tuple(loadable_result_files(all_files))
    sidecars = tuple(sidecar_result_files(all_files))
    large = tuple(large_result_files(loadable, max_auto_open_bytes=max_auto_open_bytes))
    warnings: list[str] = []
    if not loadable:
        warnings.append("Moleviaで読み込める結果ファイルが見つかりません。")
    if large:
        warnings.append(f"{len(large)} 個の大きなファイルがあります。開く前に確認してください。")
    return JobResultImportPlan(
        all_files=all_files,
        loadable_files=loadable,
        preferred_file=preferred_result_file(loadable, program_id=program_id),
        program_id=program_id,
        sidecar_files=sidecars,
        large_files=large,
        warnings=tuple(warnings),
    )


__all__ = [
    "DEFAULT_AUTO_OPEN_LIMIT_BYTES",
    "JobResultImportPlan",
    "loadable_result_files",
    "sidecar_result_files",
    "preferred_result_file",
    "large_result_files",
    "make_import_plan",
]
