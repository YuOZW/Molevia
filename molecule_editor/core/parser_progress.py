from __future__ import annotations

"""Lightweight parser progress and cancellation helpers for file loading.

The helpers in this module are intentionally independent from Qt.  Parser
modules receive them through :class:`DocumentLoadOptions`, while GUI workers
translate callbacks into status-bar updates and UX trace background phases.
"""

from dataclasses import dataclass
from typing import Any, Callable, Protocol
import threading


class ParserCancelledError(RuntimeError):
    """Raised when a file parser observes a user cancellation request."""


class ParserProgressCallback(Protocol):
    def __call__(
        self,
        *,
        phase: str,
        current: int = 0,
        total: int = 0,
        path: str = "",
        parser: str = "",
        detail: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None: ...


@dataclass
class ParserProgressEvent:
    phase: str
    current: int = 0
    total: int = 0
    path: str = ""
    parser: str = ""
    detail: str = ""
    metadata: dict[str, Any] | None = None


class ParserCancellationToken:
    """Thread-safe cancellation token shared between GUI and parser worker."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def throw_if_cancelled(self, *, phase: str = "", path: str = "") -> None:
        if self.is_cancelled():
            raise ParserCancelledError(f"Parser cancelled during {phase or 'parsing'}: {path}")


def report_parser_progress(
    options: object | None,
    phase: str,
    *,
    current: int = 0,
    total: int = 0,
    path: str = "",
    parser: str = "",
    detail: str = "",
    **metadata: Any,
) -> None:
    """Emit a parser progress callback if one is attached to load options."""

    callback = getattr(options, "parser_progress_callback", None)
    if callback is None:
        return
    callback(
        phase=str(phase or "progress"),
        current=max(0, int(current or 0)),
        total=max(0, int(total or 0)),
        path=str(path or ""),
        parser=str(parser or ""),
        detail=str(detail or ""),
        metadata={str(k): v for k, v in metadata.items()},
    )


def check_parser_cancelled(options: object | None, *, phase: str = "", path: str = "") -> None:
    """Raise :class:`ParserCancelledError` if the attached token was cancelled."""

    token = getattr(options, "parser_cancel_token", None)
    if token is not None and hasattr(token, "throw_if_cancelled"):
        token.throw_if_cancelled(phase=phase, path=path)
    elif token is not None and hasattr(token, "is_cancelled") and token.is_cancelled():
        raise ParserCancelledError(f"Parser cancelled during {phase or 'parsing'}: {path}")
