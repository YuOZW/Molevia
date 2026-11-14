from __future__ import annotations

"""Small helpers for on-demand imports.

The GUI uses these helpers to keep startup imports narrow.  They intentionally
wrap only the import operation; feature modules should still expose ordinary
functions/classes so the rest of the application remains simple and testable.
"""

from contextlib import contextmanager
from dataclasses import dataclass
import importlib
import sys
import time
from types import ModuleType
from typing import Any, Callable, Iterator, TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class LazyImportError(RuntimeError):
    """User-facing optional dependency error."""

    module_name: str
    feature_name: str
    original: BaseException

    def __str__(self) -> str:  # pragma: no cover - trivial formatting
        feature = self.feature_name or self.module_name
        return f"{feature} を使用するには Python module '{self.module_name}' が必要です: {self.original}"


def lazy_import(module_name: str) -> ModuleType:
    """Import *module_name* on demand and return the module object."""

    if module_name in sys.modules:
        return sys.modules[module_name]
    return importlib.import_module(module_name)


def import_optional(module_name: str, *, feature_name: str = "") -> ModuleType | None:
    """Return a module if available; return ``None`` for missing optional deps."""

    try:
        return lazy_import(module_name)
    except ImportError:
        return None


def require_optional(module_name: str, *, feature_name: str = "") -> ModuleType:
    """Import a required optional dependency or raise a descriptive error."""

    try:
        return lazy_import(module_name)
    except ImportError as exc:
        raise LazyImportError(module_name=module_name, feature_name=feature_name or module_name, original=exc) from exc


def import_object(module_name: str, object_name: str) -> Any:
    """Import and return ``module.object`` without importing at application startup."""

    return getattr(lazy_import(module_name), object_name)


def call_object(module_name: str, object_name: str, *args: Any, **kwargs: Any) -> Any:
    """Import ``module.object`` and call it immediately."""

    return import_object(module_name, object_name)(*args, **kwargs)


@contextmanager
def record_import_time(label: str, sink: Callable[[str, float], None] | None = None) -> Iterator[None]:
    """Tiny instrumentation hook used by startup profiling tools."""

    start = time.perf_counter()
    try:
        yield
    finally:
        elapsed = time.perf_counter() - start
        if sink is not None:
            sink(str(label), elapsed)
