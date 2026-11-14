from __future__ import annotations

"""Lightweight support/system information used by About and diagnostics."""

from collections.abc import Mapping
from importlib import metadata
import platform

from molecule_editor.version import APP_VERSION_LABEL

_PACKAGE_LABELS = (
    ("PySide6", "PySide6"), ("VTK", "vtk"), ("NumPy", "numpy"),
    ("SciPy", "scipy"), ("RDKit", "rdkit"), ("gemmi", "gemmi"), ("spglib", "spglib"),
)


def _distribution_version(name: str) -> str:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "not installed"
    except Exception as exc:  # pragma: no cover
        return f"unavailable ({type(exc).__name__})"


def _native_backend_summary() -> str:
    try:
        from molecule_editor.native import backend_summary, status
        return backend_summary(status())
    except Exception as exc:  # pragma: no cover
        return f"unavailable ({type(exc).__name__})"


def collect_system_information() -> dict[str, str]:
    os_text = " ".join(part for part in (platform.system(), platform.release(), platform.machine()) if part) or platform.platform()
    info: dict[str, str] = {
        "Molevia": APP_VERSION_LABEL,
        "OS": os_text,
        "Python": f"{platform.python_implementation()} {platform.python_version()}",
    }
    for label, package in _PACKAGE_LABELS:
        info[label] = _distribution_version(package)
    info["Native backend"] = _native_backend_summary()
    return info


def system_information_text(info: Mapping[str, object] | None = None) -> str:
    values = collect_system_information() if info is None else info
    return "\n".join(f"{key}: {value}" for key, value in values.items())
