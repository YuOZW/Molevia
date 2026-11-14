from __future__ import annotations

"""Bridge Qt window state to the Qt-independent ``config.ui_state`` store.

This module must remain light. It intentionally depends only on QtCore plus the
small UI-state model; it must not import VTK or numerical libraries during
startup.
"""

import base64

from PySide6 import QtCore

from molecule_editor.config.ui_state import UIState, load_ui_state, save_ui_state
from molecule_editor.core.workspace_modes import WorkspaceMode


def _encode_qbytearray(value: QtCore.QByteArray) -> str:
    raw = bytes(value)
    return base64.b64encode(raw).decode("ascii") if raw else ""


def _decode_qbytearray(value: str) -> QtCore.QByteArray:
    try:
        raw = base64.b64decode(str(value or "").encode("ascii"), validate=True)
    except Exception:
        raw = b""
    return QtCore.QByteArray(raw)


def _valid_workspace_mode(value: str) -> str:
    try:
        return WorkspaceMode(str(value)).value
    except Exception:
        return ""


def restore_window_ui_state(window, preferences) -> bool:  # noqa: ANN001
    """Restore remembered state and return whether window geometry was restored.

    Side-tab restoration is deferred until the first visible event loop turn so
    startup does not eagerly construct deferred tab content.
    """

    state = load_ui_state()
    restored_geometry = False
    general = getattr(preferences, "general", None)

    if bool(getattr(general, "remember_window_layout", False)):
        geometry = _decode_qbytearray(state.window_geometry)
        if not geometry.isEmpty():
            try:
                restored_geometry = bool(window.restoreGeometry(geometry))
            except Exception:
                restored_geometry = False
        main_state = _decode_qbytearray(state.window_state)
        if not main_state.isEmpty():
            try:
                window.restoreState(main_state)
            except Exception:
                pass
        _restore_splitter_sizes(getattr(window, "main_splitter", None), state.main_splitter_sizes)
        _restore_splitter_sizes(getattr(window, "left_vertical_splitter", None), state.left_splitter_sizes)

    if bool(getattr(general, "remember_workspace_mode", False)):
        mode = _valid_workspace_mode(state.last_workspace_mode)
        if mode:
            window._current_workspace_mode = mode
        tabs = getattr(window, "tabs", None)
        if tabs is not None:
            try:
                count = int(tabs.count())
            except Exception:
                count = 0
            if 0 <= int(state.active_tab_index) < count:
                # Non-zero side tabs create their contents on currentChanged.
                # Defer that work until after the main window has become visible.
                window._pending_restored_tab_index = int(state.active_tab_index)

    window._ui_state_geometry_restored = restored_geometry
    return restored_geometry


def restore_pending_workspace_tab(window) -> bool:  # noqa: ANN001
    index = getattr(window, "_pending_restored_tab_index", None)
    if index is None:
        return False
    window._pending_restored_tab_index = None
    tabs = getattr(window, "tabs", None)
    if tabs is None:
        return False
    try:
        if 0 <= int(index) < int(tabs.count()):
            tabs.setCurrentIndex(int(index))
            return True
    except Exception:
        return False
    return False


def capture_window_ui_state(window, preferences) -> UIState:  # noqa: ANN001
    """Capture concrete state according to the user's remember-* preferences."""

    existing = load_ui_state()
    general = getattr(preferences, "general", None)

    geometry = existing.window_geometry
    main_state = existing.window_state
    main_sizes = existing.main_splitter_sizes
    left_sizes = existing.left_splitter_sizes
    if bool(getattr(general, "remember_window_layout", False)):
        try:
            geometry = _encode_qbytearray(window.saveGeometry())
        except Exception:
            geometry = ""
        try:
            main_state = _encode_qbytearray(window.saveState())
        except Exception:
            main_state = ""
        main_sizes = _splitter_sizes(getattr(window, "main_splitter", None))
        left_sizes = _splitter_sizes(getattr(window, "left_vertical_splitter", None))
    else:
        geometry = ""
        main_state = ""
        main_sizes = ()
        left_sizes = ()

    workspace_mode = existing.last_workspace_mode
    tab_index = existing.active_tab_index
    if bool(getattr(general, "remember_workspace_mode", False)):
        workspace_mode = _valid_workspace_mode(getattr(window, "_current_workspace_mode", ""))
        tabs = getattr(window, "tabs", None)
        if tabs is not None:
            try:
                tab_index = max(0, int(tabs.currentIndex()))
            except Exception:
                tab_index = 0
    else:
        workspace_mode = ""
        tab_index = 0

    state = UIState(
        last_file_dialog_directory=existing.last_file_dialog_directory,
        last_workspace_mode=workspace_mode,
        window_geometry=geometry,
        window_state=main_state,
        main_splitter_sizes=main_sizes,
        left_splitter_sizes=left_sizes,
        active_tab_index=tab_index,
    )
    save_ui_state(state)
    return state


def _splitter_sizes(splitter) -> tuple[int, ...]:  # noqa: ANN001
    if splitter is None:
        return ()
    try:
        return tuple(max(0, int(value)) for value in splitter.sizes())
    except Exception:
        return ()


def _restore_splitter_sizes(splitter, sizes: tuple[int, ...]) -> None:  # noqa: ANN001
    if splitter is None or not sizes:
        return
    try:
        splitter.setSizes([int(value) for value in sizes])
    except Exception:
        pass
