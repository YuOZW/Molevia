from __future__ import annotations

"""Shared access to the canonical documentation manifest."""

from functools import lru_cache
from pathlib import Path
import tomllib
from typing import Iterable


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def manifest_path(root: Path | None = None) -> Path:
    base = project_root() if root is None else Path(root)
    return base / "docs" / "docs_manifest.toml"


@lru_cache(maxsize=4)
def _load(path_text: str) -> dict[str, object]:
    return tomllib.loads(Path(path_text).read_text(encoding="utf-8"))


def load_docs_manifest(root: Path | None = None) -> dict[str, object]:
    return dict(_load(str(manifest_path(root).resolve())))


def canonical_docs_root(root: Path | None = None) -> Path:
    base = project_root() if root is None else Path(root)
    return base / "docs"


def packaged_docs_root(root: Path | None = None) -> Path:
    base = project_root() if root is None else Path(root)
    return base / "molecule_editor" / "docs"


def _list(section: str, key: str, root: Path | None = None) -> tuple[str, ...]:
    data = load_docs_manifest(root)
    raw_section = data.get(section, {})
    if not isinstance(raw_section, dict):
        return ()
    values = raw_section.get(key, ())
    if not isinstance(values, list):
        return ()
    return tuple(str(value) for value in values)



def archive_roots(root: Path | None = None) -> tuple[str, ...]:
    return _list("archive", "roots", root)

def runtime_help_paths(root: Path | None = None) -> tuple[str, ...]:
    return _list("packaging", "runtime_help", root)


def required_beta_paths(root: Path | None = None) -> tuple[str, ...]:
    return _list("packaging", "required_beta", root)


def required_release_paths(root: Path | None = None) -> tuple[str, ...]:
    return _list("packaging", "required_release", root)


def current_doc_paths(root: Path | None = None) -> tuple[str, ...]:
    data = load_docs_manifest(root)
    section = data.get("current", {})
    if not isinstance(section, dict):
        return ()
    result: list[str] = []
    for values in section.values():
        if isinstance(values, list):
            result.extend(str(value) for value in values)
    return tuple(result)


def is_runtime_help(relative_path: str, root: Path | None = None) -> bool:
    return str(relative_path) in set(runtime_help_paths(root))


__all__ = [
    "archive_roots",
    "canonical_docs_root",
    "current_doc_paths",
    "is_runtime_help",
    "load_docs_manifest",
    "manifest_path",
    "packaged_docs_root",
    "project_root",
    "required_beta_paths",
    "required_release_paths",
    "runtime_help_paths",
]
