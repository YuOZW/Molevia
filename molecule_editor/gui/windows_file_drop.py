from __future__ import annotations

"""Windows Shell WM_DROPFILES fallback for file drag-and-drop."""

import os
import sys
import ctypes
from ctypes import create_unicode_buffer, wintypes
from pathlib import Path
from typing import Any

WM_DROPFILES = 0x0233


def is_windows_shell_drop_available() -> bool:
    return sys.platform == "win32"


def _hwnd_from_target(target: Any) -> int | None:
    try:
        # QWidget.winId() would give every child a native window. The show
        # handler repeats registration once Qt has created the real handles.
        existing_id = getattr(target, "internalWinId", None)
        hwnd = int(existing_id() if existing_id is not None else target.winId())
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None
    return hwnd or None


def enable_windows_shell_file_drop(target: Any) -> None:
    """Accept Explorer drops on an existing native QWidget or an explicit QWindow."""

    if not is_windows_shell_drop_available():
        return
    hwnd = _hwnd_from_target(target)
    if hwnd is None:
        return
    try:
        shell32 = getattr(ctypes, "windll").shell32
        shell32.DragAcceptFiles(wintypes.HWND(hwnd), True)
    except Exception:
        return


def _message_address(message: Any) -> int | None:
    if message is None:
        return None
    for converter in (int,):
        try:
            value = converter(message)
            if value:
                return int(value)
        except (TypeError, ValueError):
            pass
    method = getattr(message, "__int__", None)
    if callable(method):
        try:
            value = int(method())
            if value:
                return value
        except (TypeError, ValueError):
            pass
    return None


def paths_from_hdrop(hdrop: int) -> list[str]:
    if not is_windows_shell_drop_available() or not hdrop:
        return []
    shell32 = getattr(ctypes, "windll").shell32
    count = int(shell32.DragQueryFileW(wintypes.HANDLE(hdrop), 0xFFFFFFFF, None, 0))
    paths: list[str] = []
    try:
        for index in range(count):
            length = int(shell32.DragQueryFileW(wintypes.HANDLE(hdrop), index, None, 0))
            if length <= 0:
                continue
            buffer = create_unicode_buffer(length + 1)
            shell32.DragQueryFileW(wintypes.HANDLE(hdrop), index, buffer, length + 1)
            text = str(buffer.value or "").strip()
            if text:
                paths.append(os.path.normpath(str(Path(text))))
    finally:
        shell32.DragFinish(wintypes.HANDLE(hdrop))
    return paths


def paths_from_native_drop_message(message: Any) -> list[str]:
    """Return file paths from a Qt nativeEvent MSG pointer, if it is WM_DROPFILES."""

    if not is_windows_shell_drop_available():
        return []
    address = _message_address(message)
    if address is None:
        return []
    try:
        msg = wintypes.MSG.from_address(address)
    except Exception:
        return []
    if int(msg.message) != WM_DROPFILES:
        return []
    return paths_from_hdrop(int(msg.wParam))
