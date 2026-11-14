from __future__ import annotations

"""GUI-neutral support information shared by the diagnostics UI and tests."""

from collections.abc import Mapping
import os
from pathlib import Path

from molecule_editor.config.logging_config import default_log_dir
from molecule_editor.core.performance import perf_trace_paths, ux_trace_enabled


def support_log_information() -> dict[str, str]:
    """Return support/log locations without importing Qt or VTK.

    Performance trace paths are reported only when tracing is enabled; calling
    this helper does not enable tracing on its own.
    """

    log_dir = default_log_dir()
    paths = perf_trace_paths()
    perf_enabled = bool(paths)
    info = {
        "Application log directory": str(log_dir),
        "Application log file": str(log_dir / "molevia.log"),
        "Performance trace": "enabled" if perf_enabled else "disabled",
        "UX trace": "enabled" if ux_trace_enabled() else "disabled",
    }
    if paths:
        info["Performance trace directory"] = str(paths.get("root", ""))
    configured_root = str(os.environ.get("MOLEVIA_PERF_TRACE_DIR", "") or "").strip()
    if configured_root and not paths:
        info["Configured trace root"] = str(Path(configured_root).expanduser())
    return info


def support_log_information_text(info: Mapping[str, object] | None = None) -> str:
    values = support_log_information() if info is None else info
    return "\n".join(f"{key}: {value}" for key, value in values.items())


__all__ = ["support_log_information", "support_log_information_text"]
