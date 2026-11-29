from __future__ import annotations

"""Startup command-line helpers.

This module intentionally has no Qt dependency so tests and packaging tools can
verify double-click file-opening behavior without constructing QApplication.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

from molecule_editor.config.constants import CRYSTAL_COMPARISON_SUFFIX
from molecule_editor.io.reader_registry import supported_extensions


_QT_OPTIONS_WITH_VALUE = {
    "-platform",
    "-style",
    "-stylesheet",
    "-session",
    "-display",
    "-geometry",
    "-font",
    "-plugin",
    "-platformpluginpath",
    "-platformtheme",
    "-qwindowgeometry",
    "-qwindowicon",
    "-qwindowtitle",
}

_QT_OPTIONS_WITH_OPTIONAL_VALUE = {
    "-qmljsdebugger",
}

_QT_FLAGS_WITHOUT_VALUE = {
    "-reverse",
    "-widgetcount",
    "-nograb",
    "-dograb",
    "-sync",
}


@dataclass(frozen=True)
class StartupOpenRequest:
    """Files requested on the command line, normally by an external launcher."""

    paths: tuple[str, ...]
    ignored: tuple[str, ...] = ()

    @property
    def has_paths(self) -> bool:
        return bool(self.paths)


def _looks_like_supported_file(value: str, extensions: set[str], *, allow_option_like: bool = False) -> bool:
    if not value or (value.startswith("-") and not allow_option_like):
        return False
    path = Path(value).expanduser()
    suffix = path.suffix.lower()
    if suffix not in extensions:
        return False
    # Double-clicked files should exist.  For tests and advanced command-line use,
    # also accept syntactically supported paths so Molevia can show its normal
    # load error instead of silently ignoring the argument.
    return True


def collect_startup_open_request(
    argv: Sequence[str] | None = None,
    *,
    supported_suffixes: Iterable[str] | None = None,
) -> StartupOpenRequest:
    """Extract openable file paths from application command-line arguments.

    Qt consumes many command-line options from ``QApplication``.  Molevia only
    treats non-option arguments with supported structure/calculation suffixes as
    files.  This keeps launches such as ``main.py -platform windows:darkmode=0``
    from accidentally attempting to open Qt option values.
    """

    args = list(argv or [])
    if args:
        args = args[1:]
    exts = {str(ext).lower() for ext in (supported_suffixes or (*supported_extensions(), CRYSTAL_COMPARISON_SUFFIX))}
    paths: list[str] = []
    ignored: list[str] = []
    i = 0
    literal_files = False
    while i < len(args):
        arg = str(args[i])
        if not literal_files and arg == "--":
            literal_files = True
            i += 1
            continue
        if not literal_files and arg in _QT_OPTIONS_WITH_VALUE:
            ignored.append(arg)
            if i + 1 < len(args):
                ignored.append(str(args[i + 1]))
                i += 2
            else:
                i += 1
            continue
        if not literal_files and any(arg.startswith(opt + "=") for opt in _QT_OPTIONS_WITH_OPTIONAL_VALUE):
            ignored.append(arg)
            i += 1
            continue
        if not literal_files and arg in _QT_OPTIONS_WITH_OPTIONAL_VALUE:
            ignored.append(arg)
            if i + 1 < len(args) and not str(args[i + 1]).startswith("-"):
                ignored.append(str(args[i + 1]))
                i += 2
            else:
                i += 1
            continue
        if not literal_files and arg in _QT_FLAGS_WITHOUT_VALUE:
            ignored.append(arg)
            i += 1
            continue
        if _looks_like_supported_file(arg, exts, allow_option_like=literal_files):
            paths.append(str(Path(arg).expanduser()))
        else:
            ignored.append(arg)
        i += 1
    return StartupOpenRequest(paths=tuple(paths), ignored=tuple(ignored))


__all__ = ["StartupOpenRequest", "collect_startup_open_request"]
