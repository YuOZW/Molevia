from __future__ import annotations

from contextlib import contextmanager
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple

from molecule_editor.core.performance import perf_event, perf_span

LazyListResolver = Callable[[str, int, int, str, str], List[Any]]
LazyDictResolver = Callable[[str, int, int, str, str, dict], Dict[str, Any]]


_GAUSSIAN_NO_RESOLVE_LOCAL = threading.local()


def _no_resolve_stack() -> list[dict[str, Any]]:
    stack = getattr(_GAUSSIAN_NO_RESOLVE_LOCAL, "stack", None)
    if stack is None:
        stack = []
        _GAUSSIAN_NO_RESOLVE_LOCAL.stack = stack
    return stack


@contextmanager
def gaussian_no_resolve_context(reason: str = "", *, allow_sections: Optional[set[str]] = None, **metadata: Any):
    """Temporarily forbid Gaussian lazy payload materialization.

    Used by tree/side summaries and file-open initial display.  Explicit detail
    views should instead call ``resolve_gaussian_detail_payload`` so the trace
    records a dedicated detail resolve transaction.
    """

    entry = {"reason": str(reason or "strict_no_resolve_context"), "allow_sections": set(allow_sections or ()), "metadata": dict(metadata)}
    stack = _no_resolve_stack()
    stack.append(entry)
    try:
        yield
    finally:
        if stack and stack[-1] is entry:
            stack.pop()
        elif entry in stack:
            stack.remove(entry)


def _current_no_resolve_context(section: str = "") -> Optional[dict[str, Any]]:
    stack = getattr(_GAUSSIAN_NO_RESOLVE_LOCAL, "stack", None)
    if not stack:
        return None
    for entry in reversed(stack):
        allowed = set(entry.get("allow_sections") or ())
        if not allowed or str(section) not in allowed:
            return entry
    return None


def is_gaussian_no_resolve_active(section: str = "") -> bool:
    return _current_no_resolve_context(section) is not None


def _record_strict_no_resolve_deferred(section: str, path: str) -> None:
    entry = _current_no_resolve_context(section)
    if entry is None:
        return
    try:
        from molecule_editor.core.ux_responsiveness import ux_input_measurement_warning, ux_input_update_metadata
        ux_input_update_metadata(gaussian_strict_no_resolve_deferred=True, gaussian_strict_no_resolve_reason=str(entry.get("reason") or "strict_no_resolve_context"))
        ux_input_measurement_warning(
            reason="gaussian_lazy_resolve_deferred_strict_no_resolve_context",
            section=str(section),
            path=str(path),
            no_resolve_reason=str(entry.get("reason") or "strict_no_resolve_context"),
        )
    except Exception:
        pass
    perf_event(
        "core.gaussian_log.lazy_resolve.deferred_strict_no_resolve_context",
        path=str(path),
        section=str(section),
        reason=str(entry.get("reason") or "strict_no_resolve_context"),
    )


def should_defer_gaussian_lazy_resolve(section: str, path: str) -> bool:
    if _current_no_resolve_context(section) is not None:
        _record_strict_no_resolve_deferred(section, path)
        return True
    return _should_defer_tree_navigation_lazy_resolve(section, path)


def resolve_gaussian_detail_payload(payload: Any, *, detail: str = "gaussian_detail", section: str = "") -> Any:
    """Resolve a Gaussian lazy payload as an explicit detail-view action."""

    try:
        from molecule_editor.core.ux_responsiveness import (
            ux_input_accepted, ux_input_first_feedback, ux_input_settled, ux_input_state_commit, ux_input_transaction,
        )
        with ux_input_transaction(
            "gaussian_detail_resolve",
            input_name=str(detail or section or "gaussian_detail"),
            input_category="discrete",
            input_subtype="explicit_gaussian_detail_resolve",
            gaussian_detail_section=str(section or getattr(payload, "section", "") or ""),
        ):
            ux_input_accepted(surface="gaussian_detail")
            ux_input_first_feedback(surface="gaussian_detail")
            value = payload.resolve() if hasattr(payload, "resolve") else payload
            ux_input_state_commit(surface="gaussian_detail", reason="explicit_detail_resolve")
            ux_input_settled(surface="gaussian_detail")
            return value
    except Exception:
        return payload.resolve() if hasattr(payload, "resolve") else payload

_GAUSSIAN_LAZY_CACHE: Dict[Tuple[object, ...], Any] = {}
_GAUSSIAN_LAZY_CACHE_MAX = 256


def _cache_key(kind: str, path: str, start: int, end: int, section: str, job_type: str, extra: Optional[dict] = None) -> Tuple[object, ...]:
    extra_items = tuple(sorted((str(k), repr(v)) for k, v in dict(extra or {}).items()))
    return (kind, str(path), int(start), int(end), str(section), str(job_type or ""), extra_items)


def _cache_get(key: Tuple[object, ...]) -> Any:
    return _GAUSSIAN_LAZY_CACHE.get(key)


def _cache_put(key: Tuple[object, ...], value: Any) -> None:
    if len(_GAUSSIAN_LAZY_CACHE) >= _GAUSSIAN_LAZY_CACHE_MAX:
        try:
            _GAUSSIAN_LAZY_CACHE.pop(next(iter(_GAUSSIAN_LAZY_CACHE)))
        except Exception:
            _GAUSSIAN_LAZY_CACHE.clear()
    _GAUSSIAN_LAZY_CACHE[key] = value


def clear_gaussian_lazy_cache_for_tests() -> None:
    _GAUSSIAN_LAZY_CACHE.clear()


def _should_defer_tree_navigation_lazy_resolve(section: str, path: str) -> bool:
    """Return True when lazy Gaussian payload resolution must stay deferred.

    During a key-repeat tree_navigation burst the UI should only move the tree
    highlight.  Resolving Gaussian lazy sections here turns intermediate items
    into real work and was measured as blocked tree-navigation latency.  The
    payload remains unresolved and will resolve normally during the explicit
    final commit/detail transaction.
    """

    try:
        from molecule_editor.core.ux_responsiveness import current_ux_input

        context = current_ux_input()
        if context is None or str(getattr(context, "input_type", "") or "") != "tree_navigation":
            return False
        perf_event(
            "core.gaussian_log.lazy_resolve.deferred_tree_navigation",
            path=str(path),
            section=str(section),
            input_id=str(getattr(context, "input_id", "") or ""),
            burst_id=str(getattr(context, "burst_id", "") or ""),
        )
        return True
    except Exception:
        return False



class GaussianLazyList(list):
    """List-compatible lazy Gaussian metadata payload."""

    molevia_lazy_list = True

    def __init__(
        self,
        path: str,
        start: int,
        end: int,
        section: str,
        *,
        job_type: str = "",
        resolver: LazyListResolver,
    ) -> None:
        super().__init__()
        self.path = str(path)
        self.start = int(start)
        self.end = int(end)
        self.section = str(section)
        self.job_type = str(job_type or "")
        self._resolver = resolver
        self._resolved = False

    @property
    def is_resolved(self) -> bool:
        return self._resolved

    def preview_count(self) -> Optional[int]:
        return super().__len__() if self._resolved else None

    def resolve(self) -> List[Any]:
        if not self._resolved:
            if should_defer_gaussian_lazy_resolve(self.section, self.path):
                return []
            _record_tree_navigation_lazy_block(self.section, self.path)
            key = _cache_key("list", self.path, self.start, self.end, self.section, self.job_type)
            cached = _cache_get(key)
            if cached is None:
                with perf_span("core.gaussian_log.lazy_list.resolve", path=self.path, section=self.section, start=self.start, end=self.end):
                    payload = list(self._resolver(self.path, self.start, self.end, self.section, self.job_type))
                _cache_put(key, list(payload))
                perf_event("core.gaussian_log.lazy_list.resolved", path=self.path, section=self.section, count=len(payload), cache_hit=False)
            else:
                payload = list(cached)
                perf_event("core.gaussian_log.lazy_list.resolved", path=self.path, section=self.section, count=len(payload), cache_hit=True)
            super().clear()
            super().extend(payload)
            self._resolved = True
        return list(self)

    def _ensure_resolved(self) -> None:
        if not self._resolved:
            self.resolve()

    def __iter__(self):  # noqa: ANN204
        if not self._resolved and should_defer_gaussian_lazy_resolve(self.section, self.path):
            return iter(())
        self._ensure_resolved()
        return super().__iter__()

    def __len__(self) -> int:
        if not self._resolved and should_defer_gaussian_lazy_resolve(self.section, self.path):
            return 0
        self._ensure_resolved()
        return super().__len__()

    def __getitem__(self, index):  # noqa: ANN001, ANN204
        if not self._resolved and should_defer_gaussian_lazy_resolve(self.section, self.path):
            raise IndexError(index)
        self._ensure_resolved()
        return super().__getitem__(index)

    def __bool__(self) -> bool:
        if not self._resolved and should_defer_gaussian_lazy_resolve(self.section, self.path):
            return False
        self._ensure_resolved()
        return super().__len__() > 0

    def to_metadata(self) -> dict:
        return {"path": self.path, "start": self.start, "end": self.end, "section": self.section, "job_type": self.job_type, "kind": "GaussianLazyList"}


class GaussianLazyDict(dict):
    """Dict-compatible lazy Gaussian metadata payload."""

    molevia_lazy_dict = True

    def __init__(
        self,
        path: str,
        start: int,
        end: int,
        section: str,
        *,
        job_type: str = "",
        extra: Optional[dict] = None,
        resolver: LazyDictResolver,
    ) -> None:
        super().__init__()
        self.path = str(path)
        self.start = int(start)
        self.end = int(end)
        self.section = str(section)
        self.job_type = str(job_type or "")
        self.extra = dict(extra or {})
        self._resolver = resolver
        self._resolved = False

    @property
    def is_resolved(self) -> bool:
        return self._resolved

    def peek(self, key, default=None):  # noqa: ANN001, ANN201
        if self._resolved:
            return super().get(key, default)
        return self.extra.get(key, default)

    def has_preview_key(self, key: object) -> bool:
        if self._resolved:
            return super().__contains__(key)
        return key in self.extra

    def preview_keys(self) -> Tuple[str, ...]:
        if self._resolved:
            return tuple(str(k) for k in super().keys())
        return tuple(str(k) for k in self.extra.keys())

    def resolve(self) -> Dict[str, Any]:
        if not self._resolved:
            if should_defer_gaussian_lazy_resolve(self.section, self.path):
                return dict(self.extra)
            _record_tree_navigation_lazy_block(self.section, self.path)
            key = _cache_key("dict", self.path, self.start, self.end, self.section, self.job_type, self.extra)
            cached = _cache_get(key)
            if cached is None:
                with perf_span("core.gaussian_log.lazy_dict.resolve", path=self.path, section=self.section, start=self.start, end=self.end):
                    payload = dict(self._resolver(self.path, self.start, self.end, self.section, self.job_type, dict(self.extra)))
                _cache_put(key, dict(payload))
                perf_event("core.gaussian_log.lazy_dict.resolved", path=self.path, section=self.section, keys=len(payload), cache_hit=False)
            else:
                payload = dict(cached)
                perf_event("core.gaussian_log.lazy_dict.resolved", path=self.path, section=self.section, keys=len(payload), cache_hit=True)
            super().clear()
            super().update(payload)
            self._resolved = True
        return dict(self)

    def _ensure_resolved(self) -> None:
        if not self._resolved:
            self.resolve()

    def __getitem__(self, key):  # noqa: ANN001, ANN204
        if not self._resolved and should_defer_gaussian_lazy_resolve(self.section, self.path):
            return self.extra[key]
        self._ensure_resolved()
        return super().__getitem__(key)

    def get(self, key, default=None):  # noqa: ANN001, ANN201
        if not self._resolved and should_defer_gaussian_lazy_resolve(self.section, self.path):
            return self.extra.get(key, default)
        self._ensure_resolved()
        return super().get(key, default)

    def __contains__(self, key: object) -> bool:
        if not self._resolved and should_defer_gaussian_lazy_resolve(self.section, self.path):
            return key in self.extra
        self._ensure_resolved()
        return super().__contains__(key)

    def __iter__(self):  # noqa: ANN204
        if not self._resolved and should_defer_gaussian_lazy_resolve(self.section, self.path):
            return iter(self.extra)
        self._ensure_resolved()
        return super().__iter__()

    def __len__(self) -> int:
        if not self._resolved and should_defer_gaussian_lazy_resolve(self.section, self.path):
            return len(self.extra)
        self._ensure_resolved()
        return super().__len__()

    def __bool__(self) -> bool:
        if not self._resolved and should_defer_gaussian_lazy_resolve(self.section, self.path):
            return bool(self.extra)
        self._ensure_resolved()
        return super().__len__() > 0

    def keys(self):  # noqa: ANN201
        if not self._resolved and should_defer_gaussian_lazy_resolve(self.section, self.path):
            return dict(self.extra).keys()
        self._ensure_resolved()
        return super().keys()

    def values(self):  # noqa: ANN201
        if not self._resolved and should_defer_gaussian_lazy_resolve(self.section, self.path):
            return dict(self.extra).values()
        self._ensure_resolved()
        return super().values()

    def items(self):  # noqa: ANN201
        if not self._resolved and should_defer_gaussian_lazy_resolve(self.section, self.path):
            return dict(self.extra).items()
        self._ensure_resolved()
        return super().items()

    def copy(self) -> dict:
        if not self._resolved and should_defer_gaussian_lazy_resolve(self.section, self.path):
            return dict(self.extra)
        self._ensure_resolved()
        return dict(self)

    def to_metadata(self) -> dict:
        return {"path": self.path, "start": self.start, "end": self.end, "section": self.section, "job_type": self.job_type, "kind": "GaussianLazyDict"}

LazyTextResolver = Callable[[str, int, int, str, str], str]


def _record_tree_navigation_lazy_block(section: str, path: str) -> None:
    try:
        from molecule_editor.core.ux_responsiveness import current_ux_input, ux_input_blocked

        context = current_ux_input()
        if context is not None and context.input_type == "tree_navigation":
            ux_input_blocked(
                reason="gaussian_lazy_resolve_during_tree_navigation",
                section=str(section),
                path=str(path),
            )
    except Exception:
        return


class GaussianLazyText:
    """String-like lazy Gaussian section summary."""

    molevia_lazy_text = True

    def __init__(self, path: str, start: int, end: int, section: str, *, job_type: str = "", resolver: LazyTextResolver) -> None:
        self.path = str(path)
        self.start = int(start)
        self.end = int(end)
        self.section = str(section)
        self.job_type = str(job_type or "")
        self._resolver = resolver
        self._resolved: Optional[str] = None

    @property
    def is_resolved(self) -> bool:
        return self._resolved is not None

    def preview_text(self) -> str:
        return self._resolved or ""

    def resolve(self) -> str:
        if self._resolved is None:
            if should_defer_gaussian_lazy_resolve(self.section, self.path):
                return self.preview_text()
            _record_tree_navigation_lazy_block(self.section, self.path)
            key = _cache_key("text", self.path, self.start, self.end, self.section, self.job_type)
            cached = _cache_get(key)
            if cached is None:
                with perf_span("core.gaussian_log.lazy_section.resolve", path=self.path, section=self.section, start=self.start, end=self.end):
                    self._resolved = str(self._resolver(self.path, self.start, self.end, self.section, self.job_type))
                _cache_put(key, self._resolved)
                perf_event("core.gaussian_log.lazy_section.resolved", path=self.path, section=self.section, length=len(self._resolved), cache_hit=False)
            else:
                self._resolved = str(cached)
                perf_event("core.gaussian_log.lazy_section.resolved", path=self.path, section=self.section, length=len(self._resolved), cache_hit=True)
        return self._resolved

    def __str__(self) -> str:
        return self.resolve()

    def __bool__(self) -> bool:
        return True

    def strip(self) -> str:
        return self.resolve().strip()

    def to_metadata(self) -> dict:
        return {"path": self.path, "start": self.start, "end": self.end, "section": self.section, "job_type": self.job_type}
