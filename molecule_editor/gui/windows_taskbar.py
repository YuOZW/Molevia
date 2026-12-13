from __future__ import annotations

import os
import sys
import sysconfig
import uuid
from pathlib import Path
from typing import Any

APP_USER_MODEL_ID = "Molevia.MoleculeEditor"
LAUNCHER_ICON_RESOURCE_ID = 1
LAUNCHER_ENV_VAR = "MOLEVIA_LAUNCHER_PATH"


def _is_windows() -> bool:
    return sys.platform == "win32"


def resolve_molevia_launcher_path() -> Path | None:
    """Return the installed native Molevia.exe launcher, if available.

    The native launcher publishes its exact path through MOLEVIA_LAUNCHER_PATH.
    Direct ``python -m molecule_editor`` starts fall back to the active Python
    environment's sysconfig scripts directory.  No WinPython product path is
    hard-coded here.
    """

    from_env = os.environ.get(LAUNCHER_ENV_VAR, "").strip()
    if from_env:
        path = Path(from_env).expanduser()
        if path.is_file():
            return path.resolve()

    try:
        scripts = sysconfig.get_path("scripts")
    except Exception:
        scripts = None
    if scripts:
        candidate = Path(scripts) / "Molevia.exe"
        if candidate.is_file():
            return candidate.resolve()

    executable_dir = Path(sys.executable).resolve().parent
    for candidate in (
        executable_dir / "Scripts" / "Molevia.exe",
        executable_dir / "Molevia.exe",
    ):
        if candidate.is_file():
            return candidate.resolve()
    return None


def build_taskbar_metadata(launcher_path: Path | None = None) -> dict[str, str] | None:
    launcher = launcher_path or resolve_molevia_launcher_path()
    if launcher is None:
        return None
    launcher_text = str(launcher)
    return {
        "app_id": APP_USER_MODEL_ID,
        "relaunch_command": f'"{launcher_text}"',
        "display_name": "Molevia",
        # Negative numbers address an icon by resource ID rather than by zero-based index.
        "icon_resource": f"{launcher_text},-{LAUNCHER_ICON_RESOURCE_ID}",
    }


def _guid(value: str):
    import ctypes

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", ctypes.c_uint32),
            ("Data2", ctypes.c_uint16),
            ("Data3", ctypes.c_uint16),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    raw = uuid.UUID(value).bytes_le
    return GUID.from_buffer_copy(raw), GUID


def _configure_property_store(hwnd: int, metadata: dict[str, str]) -> bool:
    """Set taskbar relaunch properties on one native HWND.

    Failures are intentionally non-fatal: taskbar metadata must never prevent
    Molevia from starting on older/unusual Windows Shell configurations.
    """

    if not _is_windows() or not hwnd:
        return False

    try:
        import ctypes
        from ctypes import wintypes

        iid_store, GUID = _guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")
        app_fmtid, _ = _guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3")

        class PROPERTYKEY(ctypes.Structure):
            _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]

        # The four AppUserModel property keys share the same fmtid.
        keys = {
            "relaunch_command": PROPERTYKEY(app_fmtid, 2),
            "icon_resource": PROPERTYKEY(app_fmtid, 3),
            "display_name": PROPERTYKEY(app_fmtid, 4),
            "app_id": PROPERTYKEY(app_fmtid, 5),
        }

        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        propsys = ctypes.WinDLL("propsys", use_last_error=True)
        ole32 = ctypes.WinDLL("ole32", use_last_error=True)

        shell32.SHGetPropertyStoreForWindow.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(GUID),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        shell32.SHGetPropertyStoreForWindow.restype = ctypes.c_long
        propsys.InitPropVariantFromString.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
        propsys.InitPropVariantFromString.restype = ctypes.c_long
        ole32.PropVariantClear.argtypes = [ctypes.c_void_p]
        ole32.PropVariantClear.restype = ctypes.c_long

        store = ctypes.c_void_p()
        hr = shell32.SHGetPropertyStoreForWindow(wintypes.HWND(hwnd), ctypes.byref(iid_store), ctypes.byref(store))
        if hr < 0 or not store.value:
            return False

        winfunctype = ctypes.WINFUNCTYPE
        vtable = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        release = winfunctype(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])
        set_value = winfunctype(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.POINTER(PROPERTYKEY),
            ctypes.c_void_p,
        )(vtable[6])
        commit = winfunctype(ctypes.c_long, ctypes.c_void_p)(vtable[7])

        # PROPVARIANT is 24 bytes on 64-bit Windows and 16 bytes on 32-bit;
        # reserving 32 bytes is safe because the APIs receive it by pointer.
        class PROPVARIANT_BUFFER(ctypes.Structure):
            _fields_ = [("bytes", ctypes.c_ubyte * 32)]

        ok = True
        try:
            # Set relaunch information first and AppUserModel.ID last.  This
            # gives the Shell complete relaunch/icon information when it
            # re-evaluates grouping after the explicit ID changes.
            for field in ("relaunch_command", "display_name", "icon_resource", "app_id"):
                value = metadata[field]
                prop = PROPVARIANT_BUFFER()
                hr = propsys.InitPropVariantFromString(value, ctypes.byref(prop))
                if hr < 0:
                    ok = False
                    break
                try:
                    hr = set_value(store, ctypes.byref(keys[field]), ctypes.byref(prop))
                    if hr < 0:
                        ok = False
                        break
                finally:
                    ole32.PropVariantClear(ctypes.byref(prop))
            if ok:
                ok = commit(store) >= 0
        finally:
            release(store)
        return bool(ok)
    except Exception:
        return False


def configure_windows_taskbar_relaunch(window: Any) -> bool:
    """Bind a shown Qt top-level window to the native Molevia.exe launcher."""

    if not _is_windows():
        return False
    metadata = build_taskbar_metadata()
    if metadata is None:
        return False
    try:
        hwnd = int(window.winId())
    except Exception:
        return False
    return _configure_property_store(hwnd, metadata)



def build_start_menu_shortcut_metadata(launcher_path: Path | None = None) -> dict[str, str] | None:
    launcher = launcher_path or resolve_molevia_launcher_path()
    if launcher is None:
        return None
    appdata = os.environ.get("APPDATA", "").strip()
    if not appdata:
        return None
    shortcut = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Molevia.lnk"
    return {
        "shortcut_path": str(shortcut),
        "target": str(launcher),
        "working_directory": str(launcher.parent),
        "icon_resource": f"{launcher},-{LAUNCHER_ICON_RESOURCE_ID}",
        "app_id": APP_USER_MODEL_ID,
        "display_name": "Molevia",
    }


def ensure_windows_start_menu_shortcut(launcher_path: Path | None = None) -> bool:
    """Best-effort per-user canonical shortcut for Shell identity matching.

    pip has no reliable post-install hook, so the shortcut is ensured at first
    Windows startup when the native launcher can be resolved.  Failure never
    prevents Molevia from starting.
    """
    if not _is_windows():
        return False
    metadata = build_start_menu_shortcut_metadata(launcher_path)
    if metadata is None:
        return False
    try:
        import subprocess
        shortcut = Path(metadata["shortcut_path"])
        shortcut.parent.mkdir(parents=True, exist_ok=True)
        # WScript.Shell is available on supported Windows versions and avoids a
        # new pywin32 dependency.  Window AppUserModelID remains authoritative;
        # the shortcut target/icon provide the canonical pin resource.
        ps = (
            "$ws=New-Object -ComObject WScript.Shell;"
            f"$s=$ws.CreateShortcut('{str(shortcut).replace("'", "''")}');"
            f"$s.TargetPath='{metadata['target'].replace("'", "''")}';"
            f"$s.WorkingDirectory='{metadata['working_directory'].replace("'", "''")}';"
            f"$s.IconLocation='{metadata['icon_resource'].replace("'", "''")}';"
            "$s.Save()"
        )
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return completed.returncode == 0 and shortcut.is_file()
    except Exception:
        return False


def configure_windows_taskbar_before_show(window: Any) -> int | None:
    """Create the native HWND and apply Shell identity before first show."""
    if not _is_windows():
        return None
    try:
        hwnd = int(window.winId())
    except Exception:
        return None
    metadata = build_taskbar_metadata()
    if metadata is None:
        return hwnd
    _configure_property_store(hwnd, metadata)
    # A source checkout launched via python[w] main.py can share an
    # interpreter with an unrelated installed Molevia.exe. Keep its HWND
    # metadata, but leave Start menu and file registration to the launcher
    # that owns them. Starting PowerShell here also blocks first paint.
    owner = os.environ.get(LAUNCHER_ENV_VAR, "").strip()
    if not owner:
        return hwnd
    launcher = Path(owner).expanduser()
    if not launcher.is_file():
        return hwnd
    launcher = launcher.resolve()
    ensure_windows_start_menu_shortcut(launcher)
    try:
        from molecule_editor.gui.windows_file_association import register_windows_file_types

        register_windows_file_types(launcher)
    except Exception:
        pass
    return hwnd


def configure_windows_taskbar_after_show(window: Any, previous_hwnd: int | None) -> bool:
    """Reapply metadata only when Qt replaced the native handle during show."""
    if not _is_windows():
        return False
    try:
        hwnd = int(window.winId())
    except Exception:
        return False
    if previous_hwnd and hwnd == int(previous_hwnd):
        return True
    metadata = build_taskbar_metadata()
    return bool(metadata is not None and _configure_property_store(hwnd, metadata))
