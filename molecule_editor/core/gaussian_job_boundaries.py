from __future__ import annotations

"""Gaussian Link1 job-boundary detection.

Gaussian emits several equivalent transition markers around multi-job Link1
workflows.  This module is the single source of truth for recognizing,
coalescing and validating those markers before the log parser creates job
ranges.
"""

import re
from typing import Sequence

_ENTERING_RE = re.compile(r"^\s*Entering\s+Link\s*1\s*=", re.IGNORECASE)
_INTERNAL_RE = re.compile(
    r"^\s*Link\s*1\s*:\s*Proceeding\s+to\s+internal\s+job\s+step\s+number\s+\d+\.?\s*$",
    re.IGNORECASE,
)
_STANDALONE_RE = re.compile(r"^\s*-{0,8}\s*Link\s*1\s*-{0,8}\s*$", re.IGNORECASE)
_ROUTE_RE = re.compile(r"^\s*#")
_CHARGE_MULT_RE = re.compile(r"^\s*Charge\s*=\s*[+-]?\d+\s+Multiplicity\s*=\s*\d+\s*$", re.IGNORECASE)
_ORIENTATION_HEADERS = {"Standard orientation:", "Input orientation:", "Z-Matrix orientation:"}


def gaussian_link1_marker_kind(line: str) -> str:
    """Return a normalized marker kind only when the whole marker is valid."""
    if _ENTERING_RE.search(line):
        return "entering"
    if _INTERNAL_RE.search(line):
        return "internal"
    if _STANDALONE_RE.fullmatch(line):
        return "separator"
    return ""


def is_gaussian_job_start(line: str) -> bool:
    """Compatibility predicate for recognized Gaussian Link1 marker lines."""
    return bool(gaussian_link1_marker_kind(line))


def _job_payload_between_markers(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    return bool(
        _ROUTE_RE.match(line)
        or _CHARGE_MULT_RE.match(line)
        or stripped in _ORIENTATION_HEADERS
        or "SCF Done:" in line
    )


def _job_header_evidence(line: str) -> bool:
    stripped = line.strip()
    return bool(_ROUTE_RE.match(line) or _CHARGE_MULT_RE.match(line) or stripped in _ORIENTATION_HEADERS)


def gaussian_link1_candidate_clusters(
    lines: Sequence[str],
    *,
    max_marker_gap: int = 80,
) -> list[tuple[int, int]]:
    """Return ``(first_marker, last_marker)`` clusters for Link1 transitions."""
    markers = [
        (index, kind)
        for index, line in enumerate(lines)
        if (kind := gaussian_link1_marker_kind(line))
    ]
    if not markers:
        return []

    clusters: list[tuple[int, int]] = []
    first = last = markers[0][0]
    last_kind = markers[0][1]
    for index, kind in markers[1:]:
        between = lines[last + 1:index]
        close = index - last <= max_marker_gap
        no_job_payload = not any(_job_payload_between_markers(line) for line in between)
        # Gaussian can echo the next route/header between the input separator
        # and the executable-level Entering-Link marker.  That sequence still
        # represents one transition; the reverse order with actual job payload
        # normally indicates the next, distinct Link1 boundary.
        separator_to_runtime_marker = last_kind == "separator" and kind in {"entering", "internal"}
        if close and (no_job_payload or separator_to_runtime_marker):
            last = index
            last_kind = kind
            continue
        clusters.append((first, last))
        first = last = index
        last_kind = kind
    clusters.append((first, last))
    return clusters


def gaussian_link1_cluster_is_valid_boundary(
    lines: Sequence[str],
    cluster: tuple[int, int],
    *,
    max_header_scan: int = 240,
) -> bool:
    """Return whether a marker cluster is followed by a Gaussian job header."""
    _first, last = cluster
    scan_end = min(len(lines), last + 1 + max_header_scan)
    return any(_job_header_evidence(line) for line in lines[last + 1:scan_end])


def _prefix_contains_job_payload(lines: Sequence[str], end: int) -> bool:
    return any(_job_header_evidence(line) or "SCF Done:" in line for line in lines[:max(0, end)])


def gaussian_job_boundary_starts(lines: Sequence[str]) -> list[int]:
    """Return validated/coalesced job starts while always preserving job 1."""
    clusters = gaussian_link1_candidate_clusters(lines)
    validated = [
        first
        for first, last in clusters
        if gaussian_link1_cluster_is_valid_boundary(lines, (first, last))
    ]
    if not validated:
        return [0]

    starts = list(validated)
    first = starts[0]
    if first > 0 and _prefix_contains_job_payload(lines, first):
        starts.insert(0, 0)
    return sorted(set(starts)) or [0]


def gaussian_job_ranges(lines: Sequence[str]) -> list[tuple[int, int]]:
    """Return non-empty Gaussian job ranges from validated Link1 boundaries."""
    starts = gaussian_job_boundary_starts(lines)
    ranges: list[tuple[int, int]] = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(lines)
        if start < end:
            ranges.append((start, end))
    return ranges or [(0, len(lines))]


__all__ = [
    "gaussian_job_boundary_starts",
    "gaussian_job_ranges",
    "gaussian_link1_candidate_clusters",
    "gaussian_link1_cluster_is_valid_boundary",
    "gaussian_link1_marker_kind",
    "is_gaussian_job_start",
]
