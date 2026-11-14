from __future__ import annotations

from pathlib import Path
from typing import Callable, Sequence

from molecule_editor.config.ui_state import get_last_file_dialog_directory, set_last_file_dialog_directory

OpenFileGetter = Callable[[object, str, str, str], tuple[str, str]]
OpenFilesGetter = Callable[[object, str, str, str], tuple[Sequence[str], str]]
SaveFileGetter = Callable[[object, str, str, str], tuple[str, str]]


def _qfile_dialog_open_file_getter() -> OpenFileGetter:
    from PySide6 import QtWidgets

    return QtWidgets.QFileDialog.getOpenFileName


def _qfile_dialog_open_getter() -> OpenFilesGetter:
    from PySide6 import QtWidgets

    return QtWidgets.QFileDialog.getOpenFileNames


def _qfile_dialog_save_getter() -> SaveFileGetter:
    from PySide6 import QtWidgets

    return QtWidgets.QFileDialog.getSaveFileName


def _existing_preferred_location(preferred_path: str | Path | None) -> str:
    if preferred_path is None or not str(preferred_path).strip():
        return ""
    try:
        candidate = Path(preferred_path).expanduser()
        if candidate.is_dir():
            return str(candidate)
        if candidate.exists() and candidate.parent.is_dir():
            return str(candidate)
        if candidate.parent != candidate and candidate.parent.is_dir():
            return str(candidate)
    except OSError:
        return ""
    return ""


def _initial_open_path(*, preferred_path: str | Path | None = None, fallback: str = "") -> str:
    preferred = _existing_preferred_location(preferred_path)
    if preferred:
        candidate = Path(preferred)
        if candidate.is_dir():
            return preferred
        return str(candidate.parent)
    shared = get_last_file_dialog_directory()
    return shared or fallback


def _initial_save_path(
    *,
    suggested_name: str = "",
    preferred_path: str | Path | None = None,
    fallback: str = "",
) -> str:
    preferred = _existing_preferred_location(preferred_path)
    if preferred:
        candidate = Path(preferred)
        if candidate.is_dir():
            return str(candidate / suggested_name) if suggested_name else str(candidate)
        return str(candidate)
    shared = get_last_file_dialog_directory()
    if shared:
        return str(Path(shared) / suggested_name) if suggested_name else shared
    if fallback:
        fallback_path = Path(fallback)
        if suggested_name and fallback_path.is_dir():
            return str(fallback_path / suggested_name)
        return fallback
    return suggested_name


def _remember_selected_file(path: str | Path) -> None:
    if not str(path).strip():
        return
    try:
        set_last_file_dialog_directory(Path(path).expanduser().parent)
    except OSError:
        # The selected path has already been returned by QFileDialog.  Failure to
        # persist optional UI history must not block the actual open/save action.
        return



def get_open_file_name(
    parent: object,
    *,
    title: str,
    file_filter: str,
    preferred_path: str | Path | None = None,
    fallback: str = "",
    dialog_getter: OpenFileGetter | None = None,
) -> tuple[str, str]:
    getter = dialog_getter or _qfile_dialog_open_file_getter()
    initial = _initial_open_path(preferred_path=preferred_path, fallback=fallback)
    path, selected_filter = getter(parent, title, initial, file_filter)
    path = str(path)
    if path:
        _remember_selected_file(path)
    return path, selected_filter

def get_open_file_names(
    parent: object,
    *,
    title: str,
    file_filter: str,
    preferred_path: str | Path | None = None,
    fallback: str = "",
    dialog_getter: OpenFilesGetter | None = None,
) -> tuple[list[str], str]:
    getter = dialog_getter or _qfile_dialog_open_getter()
    initial = _initial_open_path(preferred_path=preferred_path, fallback=fallback)
    paths, selected_filter = getter(parent, title, initial, file_filter)
    normalized_paths = [str(path) for path in paths]
    if normalized_paths:
        _remember_selected_file(normalized_paths[0])
    return normalized_paths, selected_filter


def get_save_file_name(
    parent: object,
    *,
    title: str,
    suggested_name: str,
    file_filter: str,
    preferred_path: str | Path | None = None,
    fallback: str = "",
    dialog_getter: SaveFileGetter | None = None,
) -> tuple[str, str]:
    getter = dialog_getter or _qfile_dialog_save_getter()
    initial = _initial_save_path(
        suggested_name=suggested_name,
        preferred_path=preferred_path,
        fallback=fallback,
    )
    path, selected_filter = getter(parent, title, initial, file_filter)
    path = str(path)
    if path:
        _remember_selected_file(path)
    return path, selected_filter
