from __future__ import annotations

from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
from typing import Iterable, Union

from molecule_editor.config.logging_config import get_logger

_LOG = get_logger(__name__)
PathLike = Union[str, Path]


@dataclass(frozen=True)
class UIState:
    """Persistent UI history/state that is deliberately not a user preference.

    Preferences answer *whether* Molevia should remember workspace/window state.
    This object stores the concrete state captured from the previous session.
    Keeping the two layers separate prevents transient geometry/history from
    leaking into portable Preferences export/import.
    """

    last_file_dialog_directory: str = ""
    last_workspace_mode: str = ""
    window_geometry: str = ""
    window_state: str = ""
    main_splitter_sizes: tuple[int, ...] = ()
    left_splitter_sizes: tuple[int, ...] = ()
    active_tab_index: int = 0

    @classmethod
    def from_dict(cls, data: dict) -> "UIState":
        return cls(
            last_file_dialog_directory=str(data.get("last_file_dialog_directory", "") or ""),
            last_workspace_mode=str(data.get("last_workspace_mode", "") or ""),
            window_geometry=str(data.get("window_geometry", "") or ""),
            window_state=str(data.get("window_state", "") or ""),
            main_splitter_sizes=_int_tuple(data.get("main_splitter_sizes", ())),
            left_splitter_sizes=_int_tuple(data.get("left_splitter_sizes", ())),
            active_tab_index=_safe_nonnegative_int(data.get("active_tab_index", 0)),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "last_file_dialog_directory": self.last_file_dialog_directory,
            "last_workspace_mode": self.last_workspace_mode,
            "window_geometry": self.window_geometry,
            "window_state": self.window_state,
            "main_splitter_sizes": list(self.main_splitter_sizes),
            "left_splitter_sizes": list(self.left_splitter_sizes),
            "active_tab_index": int(self.active_tab_index),
        }


def _int_tuple(value: object) -> tuple[int, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    result: list[int] = []
    for item in value:
        try:
            integer = int(item)
        except Exception:
            continue
        if integer >= 0:
            result.append(integer)
    return tuple(result)


def _safe_nonnegative_int(value: object) -> int:
    try:
        return max(0, int(value))
    except Exception:
        return 0


def default_ui_state_path() -> Path:
    """Return a writable per-user location for Molevia's transient UI history."""

    override = os.environ.get("MOLEVIA_UI_STATE_PATH", "").strip()
    if override:
        return Path(override).expanduser()
    appdata = os.environ.get("APPDATA", "").strip()
    if appdata:
        return Path(appdata).expanduser() / "Molevia" / "ui_state.json"
    return Path.home() / ".molevia" / "ui_state.json"


def load_ui_state(path: PathLike | None = None) -> UIState:
    state_path = Path(path).expanduser() if path is not None else default_ui_state_path()
    try:
        if not state_path.exists():
            return UIState()
        data = json.loads(state_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return UIState()
        return UIState.from_dict(data)
    except Exception:
        _LOG.exception("Failed to load UI state; using defaults")
        return UIState()


def save_ui_state(state: UIState, path: PathLike | None = None) -> None:
    state_path = Path(path).expanduser() if path is not None else default_ui_state_path()
    state_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(state.to_dict(), ensure_ascii=False, indent=2) + "\n"
    temporary_path = state_path.with_name(f".{state_path.name}.tmp")
    try:
        temporary_path.write_text(payload, encoding="utf-8")
        temporary_path.replace(state_path)
    except Exception:
        try:
            temporary_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise


def update_ui_state(path: PathLike | None = None, **changes: object) -> UIState:
    """Atomically update selected UI-state fields while preserving the rest."""

    state = load_ui_state(path=path)
    allowed = {name for name in UIState.__dataclass_fields__}
    clean = {key: value for key, value in changes.items() if key in allowed}
    updated = replace(state, **clean)
    save_ui_state(updated, path=path)
    return updated


def set_last_file_dialog_directory(directory: PathLike, path: PathLike | None = None) -> None:
    value = str(Path(directory).expanduser()) if str(directory) else ""
    update_ui_state(path=path, last_file_dialog_directory=value)


def get_last_file_dialog_directory(path: PathLike | None = None) -> str:
    """Return the stored directory only when it is currently usable."""

    value = load_ui_state(path=path).last_file_dialog_directory.strip()
    if not value:
        return ""
    try:
        directory = Path(value).expanduser()
        if directory.is_dir():
            return str(directory)
    except OSError:
        return ""
    return ""


def clear_window_layout_state(path: PathLike | None = None) -> UIState:
    """Forget concrete window/dock/splitter geometry but keep other UI history."""

    return update_ui_state(
        path=path,
        window_geometry="",
        window_state="",
        main_splitter_sizes=(),
        left_splitter_sizes=(),
    )


def clear_workspace_state(path: PathLike | None = None) -> UIState:
    """Forget the last workspace/tab selection without clearing file history."""

    return update_ui_state(path=path, last_workspace_mode="", active_tab_index=0)


def clear_saved_window_and_workspace_state(path: PathLike | None = None) -> UIState:
    """Reset remembered workspace/window state while preserving unrelated UI history."""

    state = clear_window_layout_state(path=path)
    return update_ui_state(path=path, last_workspace_mode="", active_tab_index=0)
