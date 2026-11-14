from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from molecule_editor.core.models import Molecule

Validator = Callable[[Any, "Molecule | None"], Any]
Predicate = Callable[["Molecule | None"], bool]
Serializer = Callable[[Any], Any]


@dataclass(frozen=True)
class SettingDefinition:
    """Registry entry for one scoped setting.

    ``persistent_path`` maps the setting to the canonical ``MoleviaPreferences``
    schema. ``persistent_attr`` is retained only for legacy AppSettings migration
    compatibility and must not be used by new runtime code. Settings without a
    canonical path use ``default_value`` as their persistent fallback.
    """

    key: str
    section: str
    label: str
    persistent_path: str | None = None
    persistent_attr: str | None = None
    default_value: Any | None = None
    value_type: type | tuple[type, ...] = str
    allowed_values: tuple[Any, ...] | None = None
    invalidates: frozenset[str] = field(default_factory=frozenset)
    validator: Validator | None = None
    serializer: Serializer | None = None
    deserializer: Serializer | None = None

    def normalize(self, value: Any, molecule: "Molecule | None" = None) -> Any:
        """Validate and normalize a value for this setting.

        Invalid values fall back to ``default_value`` when possible.  This
        method intentionally does not consult AppSettings; resolver fallback
        order is responsible for trying runtime and persistent values first.
        """
        if self.deserializer is not None:
            value = self.deserializer(value)
        if self.validator is not None:
            return self.validator(value, molecule)
        if self.allowed_values is not None and value not in self.allowed_values:
            if self.default_value in self.allowed_values:
                return self.default_value
            return self.allowed_values[0] if self.allowed_values else self.default_value
        if value is None:
            return self.default_value
        if self.value_type is bool:
            return bool(value)
        if self.value_type is int:
            try:
                return int(value)
            except Exception:
                return self.default_value
        if self.value_type is float:
            try:
                return float(value)
            except Exception:
                return self.default_value
        if self.value_type is str:
            return str(value)
        if isinstance(self.value_type, tuple) and not isinstance(value, self.value_type):
            return self.default_value
        return value

    def to_storage(self, value: Any) -> Any:
        value = self.normalize(value)
        if self.serializer is not None:
            return self.serializer(value)
        return value


@dataclass(frozen=True)
class SettingSectionDefinition:
    """A UI-level settings group controlled by one override checkbox."""

    key: str
    label: str
    setting_keys: tuple[str, ...]
    supports_structure_override: bool = True
    enabled_predicate: Predicate | None = None

    def is_enabled_for(self, molecule: "Molecule | None") -> bool:
        if self.enabled_predicate is None:
            return True
        try:
            return bool(self.enabled_predicate(molecule))
        except Exception:
            return False
