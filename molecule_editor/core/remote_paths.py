from __future__ import annotations

"""Path and shell-quoting helpers for remote computational jobs.

The helpers here deliberately avoid SSH libraries and Qt imports.  Stage 13
uses generated shell commands/scripts plus mockable transport objects so the
remote workflow can be tested without an actual cluster.
"""

from dataclasses import dataclass
from pathlib import PurePosixPath
import posixpath
import re
import shlex
from typing import Iterable

_SAFE_JOB_CHARS_RE = re.compile(r"[^0-9A-Za-z_.-]+")


def shell_quote(value: object) -> str:
    """Quote a value for POSIX remote shell snippets."""

    return shlex.quote(str(value))


def sanitize_remote_name(value: str, *, fallback: str = "molevia_job") -> str:
    text = _SAFE_JOB_CHARS_RE.sub("_", (value or "").strip()).strip("._-")
    return text or fallback


def join_remote_path(*parts: str) -> str:
    """Join remote POSIX path parts without touching the local platform."""

    cleaned = [str(part).strip() for part in parts if str(part).strip()]
    if not cleaned:
        return "."
    # Preserve an absolute first part.
    first = cleaned[0]
    rest = cleaned[1:]
    return posixpath.normpath(posixpath.join(first, *rest)) if rest else posixpath.normpath(first)


def remote_file_uri(host: str, path: str, *, user: str = "", port: int | None = None) -> str:
    user_host = f"{user}@{host}" if user else host
    suffix = f":{path}"
    if port and int(port) != 22:
        return f"ssh://{user_host}:{int(port)}{path if path.startswith('/') else '/' + path}"
    return user_host + suffix


@dataclass(frozen=True)
class RemotePathSet:
    """Canonical file locations used by a staged remote job."""

    remote_job_dir: str
    input_file: str
    submit_script: str
    stdout_file: str
    stderr_file: str
    primary_log_file: str

    @classmethod
    def for_job(
        cls,
        *,
        remote_root: str,
        job_name: str,
        input_filename: str,
        log_filename: str | None = None,
    ) -> "RemotePathSet":
        safe = sanitize_remote_name(job_name)
        root = remote_root.rstrip("/") or "."
        job_dir = join_remote_path(root, safe)
        log_name = log_filename or f"{safe}.log"
        return cls(
            remote_job_dir=job_dir,
            input_file=join_remote_path(job_dir, input_filename),
            submit_script=join_remote_path(job_dir, "submit.sh"),
            stdout_file=join_remote_path(job_dir, "stdout.txt"),
            stderr_file=join_remote_path(job_dir, "stderr.txt"),
            primary_log_file=join_remote_path(job_dir, log_name),
        )


def export_lines(lines: Iterable[str]) -> str:
    return "\n".join(line.rstrip() for line in lines if line is not None).rstrip() + "\n"
