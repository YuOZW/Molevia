from __future__ import annotations

"""Qt-independent resolution of Structure Builder user template files."""

import json
from pathlib import Path

from molecule_editor.config.constants import DEFAULT_FUNCTIONAL_GROUP_CONFIG_PATH


def _is_functional_group_library(path: Path) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return False
    return isinstance(data, dict) and isinstance(data.get("groups"), list)


def resolve_builder_template_path(configured_path: str | Path | None) -> Path:
    """Resolve the preferred functional-group template library.

    Empty, missing, or malformed user paths fall back to Molevia's packaged
    functional-group library so opening the builder never fails because of a
    stale Preferences value. Relative legacy paths remain relative to the
    packaged config directory.
    """

    text = str(configured_path or "").strip()
    if not text:
        return DEFAULT_FUNCTIONAL_GROUP_CONFIG_PATH
    candidate = Path(text).expanduser()
    if not candidate.is_absolute():
        candidate = DEFAULT_FUNCTIONAL_GROUP_CONFIG_PATH.parent / candidate
    if candidate.is_file() and _is_functional_group_library(candidate):
        return candidate
    return DEFAULT_FUNCTIONAL_GROUP_CONFIG_PATH


__all__ = ["resolve_builder_template_path"]
