from __future__ import annotations

"""Structured diagnostics for user-facing error dialogs."""

from dataclasses import asdict, dataclass, field
from traceback import format_exception
from typing import Any, Literal

from molecule_editor.core.help_topics import topic_for_error_code

Severity = Literal["info", "warning", "error", "critical"]


@dataclass(frozen=True)
class DiagnosticMessage:
    severity: Severity
    user_message: str
    developer_detail: str = ""
    error_code: str = ""
    help_topic: str = ""
    context: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.help_topic:
            object.__setattr__(self, "help_topic", topic_for_error_code(self.error_code))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def copy_text(self) -> str:
        parts = [f"Severity: {self.severity}", f"Message: {self.user_message}"]
        if self.error_code:
            parts.append(f"Error code: {self.error_code}")
        if self.help_topic:
            parts.append(f"Help topic: {self.help_topic}")
        if self.context:
            parts.append("Context:")
            parts.extend(f"  {key}: {value}" for key, value in sorted(self.context.items()))
        if self.developer_detail:
            parts.append("Detail:")
            parts.append(self.developer_detail)
        return "\n".join(parts) + "\n"


@dataclass(frozen=True)
class DiagnosticBundle:
    title: str
    messages: tuple[DiagnosticMessage, ...]

    def worst_severity(self) -> Severity:
        rank = {"info": 0, "warning": 1, "error": 2, "critical": 3}
        if not self.messages:
            return "info"
        return max((msg.severity for msg in self.messages), key=lambda item: rank[item])  # type: ignore[return-value]

    def copy_text(self) -> str:
        blocks = [f"# {self.title}"]
        blocks.extend(msg.copy_text().rstrip() for msg in self.messages)
        return "\n\n".join(blocks) + "\n"


def diagnostic_from_exception(
    exc: BaseException,
    *,
    user_message: str = "処理中にエラーが発生しました。",
    severity: Severity = "error",
    error_code: str = "",
    context: dict[str, Any] | None = None,
) -> DiagnosticMessage:
    detail = "".join(format_exception(type(exc), exc, exc.__traceback__))
    return DiagnosticMessage(
        severity=severity,
        user_message=user_message,
        developer_detail=detail,
        error_code=error_code or type(exc).__name__,
        context=context or {},
    )
