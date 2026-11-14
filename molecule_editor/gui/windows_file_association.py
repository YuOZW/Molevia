from __future__ import annotations

"""Per-user Windows file-type registration for Molevia.

The model builder is platform independent so packaging/tests can verify the
Shell contract without touching a registry.  Runtime writes are restricted to
HKCU and never overwrite Explorer's protected UserChoice selection.
"""

import sys
from pathlib import Path
from typing import Any

from molecule_editor.io.reader_registry import reader_specs

_CAPABILITIES_KEY = r"Software\Molevia\Capabilities"
_REGISTERED_APPLICATIONS_KEY = r"Software\RegisteredApplications"
_CLASSES_KEY = r"Software\Classes"
_APPLICATION_KEY = rf"{_CLASSES_KEY}\Applications\Molevia.exe"

_TYPE_SLUGS = {
    (".xyz",): "xyz",
    (".mol",): "mol",
    (".sdf",): "sdf",
    (".mol2",): "mol2",
    (".pdb",): "pdb",
    (".com", ".gjf"): "gaussian-input",
    (".cif",): "cif",
    (".cube", ".cub"): "cube",
    (".fchk", ".fch"): "fchk",
    (".molden", ".mold"): "molden",
    (".dump", ".lammpstrj"): "lammps-trajectory",
    (".log", ".out"): "calculation-output",
}

_TYPE_NAMES = {
    "xyz": "Molevia XYZ構造",
    "mol": "Molevia MOL構造",
    "sdf": "Molevia SDF構造",
    "mol2": "Molevia MOL2構造",
    "pdb": "Molevia PDB構造",
    "gaussian-input": "Molevia Gaussian入力ファイル",
    "cif": "Molevia CIF結晶構造",
    "cube": "Molevia Cubeボリューム",
    "fchk": "Molevia Gaussian FCHK",
    "molden": "Molevia Moldenファイル",
    "lammps-trajectory": "Molevia LAMMPS軌跡",
    "calculation-output": "Molevia 計算出力",
}


def _is_windows() -> bool:
    return sys.platform == "win32"


def _quoted_open_command(launcher: Path) -> str:
    return f'"{launcher}" "%1"'


def build_windows_file_type_registration(launcher_path: str | Path) -> dict[str, Any]:
    launcher = Path(launcher_path)
    icon = f"{launcher},-1"
    progids: dict[str, dict[str, Any]] = {}
    extension_map: dict[str, str] = {}
    for spec in reader_specs():
        extensions = tuple(str(ext).lower() for ext in spec.extensions)
        slug = _TYPE_SLUGS.get(extensions, extensions[0].lstrip(".").replace(".", "-"))
        progid = f"Molevia.File.{slug}"
        progids[progid] = {
            "extensions": extensions,
            "description": _TYPE_NAMES.get(slug, f"Molevia {spec.label or slug}"),
            "default_icon": icon,
            "open_command": _quoted_open_command(launcher),
        }
        for extension in extensions:
            extension_map[extension] = progid
    return {
        "launcher_path": str(launcher),
        "icon_resource": icon,
        "progids": progids,
        "extension_map": extension_map,
        "capabilities_key": _CAPABILITIES_KEY,
        "registered_applications_key": _REGISTERED_APPLICATIONS_KEY,
        "application_key": _APPLICATION_KEY,
        "registered_application_name": "Molevia",
        "registered_application_value": _CAPABILITIES_KEY,
        "open_command": _quoted_open_command(launcher),
    }


def _set_value(winreg, root, key_path: str, name: str, value: str) -> bool:  # noqa: ANN001
    changed = False
    with winreg.CreateKeyEx(root, key_path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
        try:
            current, _kind = winreg.QueryValueEx(key, name)
        except FileNotFoundError:
            current = None
        if current != value:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
            changed = True
    return changed


def _notify_association_changed() -> None:
    if not _is_windows():
        return
    try:
        import ctypes

        SHCNE_ASSOCCHANGED = 0x08000000
        SHCNF_IDLIST = 0x0000
        ctypes.windll.shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None)
    except Exception:
        pass


def register_windows_file_types(launcher_path: str | Path) -> bool:
    """Register Molevia as an Open-With candidate and icon owner under HKCU."""
    if not _is_windows():
        return False
    try:
        import winreg

        model = build_windows_file_type_registration(launcher_path)
        root = winreg.HKEY_CURRENT_USER
        changed = False
        for progid, record in model["progids"].items():
            base = rf"{_CLASSES_KEY}\{progid}"
            changed |= _set_value(winreg, root, base, "", str(record["description"]))
            changed |= _set_value(winreg, root, rf"{base}\DefaultIcon", "", str(record["default_icon"]))
            changed |= _set_value(winreg, root, rf"{base}\shell\open\command", "", str(record["open_command"]))
        for extension, progid in model["extension_map"].items():
            changed |= _set_value(winreg, root, rf"{_CLASSES_KEY}\{extension}\OpenWithProgids", progid, "")
            changed |= _set_value(winreg, root, rf"{_CAPABILITIES_KEY}\FileAssociations", extension, progid)
        changed |= _set_value(winreg, root, _CAPABILITIES_KEY, "ApplicationName", "Molevia")
        changed |= _set_value(winreg, root, _CAPABILITIES_KEY, "ApplicationDescription", "Molevia 分子エディタ")
        changed |= _set_value(
            winreg,
            root,
            _REGISTERED_APPLICATIONS_KEY,
            str(model["registered_application_name"]),
            str(model["registered_application_value"]),
        )

        # Explorer also consults Applications\Molevia.exe when the user chooses
        # the executable directly from "Open with".
        changed |= _set_value(winreg, root, _APPLICATION_KEY, "FriendlyAppName", "Molevia")
        changed |= _set_value(winreg, root, rf"{_APPLICATION_KEY}\DefaultIcon", "", str(model["icon_resource"]))
        changed |= _set_value(winreg, root, rf"{_APPLICATION_KEY}\shell\open\command", "", str(model["open_command"]))
        for extension in model["extension_map"]:
            changed |= _set_value(winreg, root, rf"{_APPLICATION_KEY}\SupportedTypes", extension, "")
        if changed:
            _notify_association_changed()
        return True
    except Exception:
        return False


def _delete_value_if_present(winreg, root, key_path: str, name: str) -> bool:  # noqa: ANN001
    try:
        with winreg.OpenKey(root, key_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


def _delete_tree(winreg, root, key_path: str) -> bool:  # noqa: ANN001
    try:
        with winreg.OpenKey(root, key_path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
            children: list[str] = []
            index = 0
            while True:
                try:
                    children.append(winreg.EnumKey(key, index))
                    index += 1
                except OSError:
                    break
        for child in children:
            _delete_tree(winreg, root, key_path + "\\" + child)
        winreg.DeleteKey(root, key_path)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


def unregister_windows_file_types() -> bool:
    """Remove only keys/values owned by Molevia; shared extension keys remain."""
    if not _is_windows():
        return False
    try:
        import winreg

        # Build from an arbitrary launcher path only to derive extension/ProgID
        # ownership. No path value is written by this operation.
        model = build_windows_file_type_registration(Path("Molevia.exe"))
        root = winreg.HKEY_CURRENT_USER
        changed = False
        for extension, progid in model["extension_map"].items():
            changed |= _delete_value_if_present(winreg, root, rf"{_CLASSES_KEY}\{extension}\OpenWithProgids", progid)
            changed |= _delete_value_if_present(winreg, root, rf"{_CAPABILITIES_KEY}\FileAssociations", extension)
        for progid in model["progids"]:
            changed |= _delete_tree(winreg, root, rf"{_CLASSES_KEY}\{progid}")
        changed |= _delete_tree(winreg, root, _APPLICATION_KEY)
        changed |= _delete_value_if_present(winreg, root, _REGISTERED_APPLICATIONS_KEY, "Molevia")
        changed |= _delete_tree(winreg, root, _CAPABILITIES_KEY)
        if changed:
            _notify_association_changed()
        return True
    except Exception:
        return False
