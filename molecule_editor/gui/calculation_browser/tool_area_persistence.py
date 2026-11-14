from __future__ import annotations

"""Persistent page/control helpers for the calculation-browser tool area.

Tool view pages are keyed by build signature so switching away from a schema
and returning to it can reuse the already-created ToolSection/control tree.
The helpers avoid Qt dynamic properties for Python object references because
plain attributes are more predictable across PySide6 versions.
"""

from hashlib import sha1
from typing import Any, Iterable


def tool_area_page_key(state_value: str, build_signature: object | None) -> str:
    if build_signature is None:
        return str(state_value)
    digest = sha1(repr(build_signature).encode("utf-8", "replace")).hexdigest()[:16]
    return f"{state_value}|{digest}"


def capture_control_refs(owner: object, attr_names: Iterable[str]) -> dict[str, Any]:
    refs: dict[str, Any] = {}
    for name in attr_names:
        try:
            refs[name] = getattr(owner, name)
        except Exception:
            refs[name] = None
    return refs


def restore_control_refs(owner: object, refs: dict[str, Any]) -> None:
    for name, value in refs.items():
        try:
            setattr(owner, name, value)
        except Exception:
            continue
