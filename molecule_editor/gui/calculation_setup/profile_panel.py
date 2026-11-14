from __future__ import annotations

"""Profile-panel helpers for calculation setup refactoring."""

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


@dataclass(frozen=True)
class ProfileSummary:
    path: Path
    display_name: str
    program: str


def summarize_profile(path: str | Path, payload: Mapping[str, object]) -> ProfileSummary:
    profile_path = Path(path)
    display_name = str(payload.get("profile_name") or profile_path.stem)
    program = str(payload.get("program") or "")
    return ProfileSummary(path=profile_path, display_name=display_name, program=program)
