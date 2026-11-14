from __future__ import annotations

from enum import Enum


class SettingScope(str, Enum):
    """Where a section reads its effective setting values from."""

    PERSISTENT = "persistent"
    RUNTIME = "runtime"
    STRUCTURE = "structure"

    @classmethod
    def coerce(cls, value: object, default: "SettingScope" = None) -> "SettingScope":
        if default is None:
            default = cls.RUNTIME
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value))
        except Exception:
            return default


class SettingsWriteTarget(str, Enum):
    """Explicit target used by menus, preferences, and structure tools."""

    PERSISTENT = "persistent"
    RUNTIME = "runtime"
    STRUCTURE = "structure"

    @classmethod
    def coerce(cls, value: object) -> "SettingsWriteTarget":
        if isinstance(value, cls):
            return value
        return cls(str(value))
