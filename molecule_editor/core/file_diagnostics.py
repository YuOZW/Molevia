from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class FileDiagnostic:
    """Structured information about a file parsing or loading problem."""

    path: str
    format: str = "unknown"
    parser: str = "unknown"
    failed_section: str = ""
    line_number: Optional[int] = None
    user_message: str = ""
    developer_message: str = ""
    original_exception_type: str = ""

    @property
    def location(self) -> str:
        if self.line_number is None:
            return self.failed_section
        if self.failed_section:
            return f"{self.failed_section}: line {self.line_number}"
        return f"line {self.line_number}"

    def brief(self) -> str:
        detail = self.user_message or self.developer_message or "ファイルの読み込みに失敗しました。"
        if self.location:
            return f"{detail} ({self.location})"
        return detail

    def as_metadata(self) -> dict[str, object]:
        return {
            "path": self.path,
            "format": self.format,
            "parser": self.parser,
            "failed_section": self.failed_section,
            "line_number": self.line_number,
            "user_message": self.user_message,
            "developer_message": self.developer_message,
            "original_exception_type": self.original_exception_type,
        }


class FileLoadError(ValueError):
    """Exception carrying a structured diagnostic for failed file loads."""

    def __init__(self, diagnostic: FileDiagnostic):
        super().__init__(diagnostic.brief())
        self.diagnostic = diagnostic


def format_from_path(path: str | Path) -> str:
    suffix = Path(path).suffix.lower().lstrip(".")
    return suffix or "unknown"


def diagnostic_from_exception(
    path: str | Path,
    exc: BaseException,
    *,
    parser: str = "molecule_io",
    failed_section: str = "",
    line_number: int | None = None,
    user_message: str = "",
) -> FileDiagnostic:
    fmt = format_from_path(path)
    message = user_message or str(exc) or "ファイルの読み込みに失敗しました。"
    return FileDiagnostic(
        path=str(path),
        format=fmt,
        parser=parser,
        failed_section=failed_section,
        line_number=line_number,
        user_message=message,
        developer_message=f"{type(exc).__name__}: {exc}",
        original_exception_type=type(exc).__name__,
    )


def raise_file_load_error(
    path: str | Path,
    exc: BaseException,
    *,
    parser: str = "molecule_io",
    failed_section: str = "",
    line_number: int | None = None,
    user_message: str = "",
) -> None:
    raise FileLoadError(
        diagnostic_from_exception(
            path,
            exc,
            parser=parser,
            failed_section=failed_section,
            line_number=line_number,
            user_message=user_message,
        )
    ) from exc
