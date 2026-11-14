from __future__ import annotations

"""Tiny JSON-lines store for remote job dashboard state."""

import json
from pathlib import Path
from typing import Iterable

from molecule_editor.core.remote_jobs import RemoteJobState


class RemoteJobStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def load(self) -> list[RemoteJobState]:
        if not self.path.exists():
            return []
        jobs: list[RemoteJobState] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                jobs.append(RemoteJobState.from_dict(json.loads(line)))
        return jobs

    def save_all(self, jobs: Iterable[RemoteJobState]) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = "\n".join(json.dumps(job.to_dict(), ensure_ascii=False) for job in jobs)
        self.path.write_text(text + ("\n" if text else ""), encoding="utf-8")
        return self.path

    def upsert(self, job: RemoteJobState) -> Path:
        jobs = [existing for existing in self.load() if existing.job_uuid != job.job_uuid]
        jobs.append(job)
        return self.save_all(jobs)
