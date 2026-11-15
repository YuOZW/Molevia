from __future__ import annotations

"""Audit Molevia's canonical/current/runtime documentation layout."""

import argparse
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from molecule_editor.core.docs_manifest import (
    archive_roots,
    canonical_docs_root,
    current_doc_paths,
    required_release_paths,
    runtime_help_paths,
)
from molecule_editor.core.help_topics import builtin_help_topics
from tools.sync_packaged_docs import check_packaged_docs

_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def _current_inventory(docs: Path, expected: set[str]) -> set[str]:
    """Return files that belong to the maintained current-doc surface."""

    actual: set[str] = set()
    for root_name in ("user", "reference", "developer"):
        root = docs / root_name
        if root.exists():
            for path in root.rglob("*"):
                if not path.is_file():
                    continue
                relative = path.relative_to(docs).as_posix()
                # Keep the local Codex workflow note out of public docs checks.
                if relative != "developer/codex.md":
                    actual.add(relative)
    for relative in ("index.md", "assets/icon_catalog.png", "releases/CHANGELOG.md"):
        if (docs / relative).is_file():
            actual.add(relative)
    # The active release detail is explicitly named by the manifest. Historical
    # release notes live beside it but are not current-document orphans.
    actual.update(
        relative
        for relative in expected
        if relative.startswith("releases/") and relative != "releases/CHANGELOG.md" and (docs / relative).is_file()
    )
    return actual


def _resolve_link(root: Path, source: Path, raw_target: str) -> Path | None:
    target = raw_target.strip().split(maxsplit=1)[0].strip("<>")
    if not target or target.startswith(("#", "http://", "https://", "mailto:", "tel:", "help://")):
        return None
    path_part = target.split("#", 1)[0].split("?", 1)[0]
    if not path_part:
        return None
    if path_part.startswith("/"):
        return root / path_part.lstrip("/")
    if path_part.startswith("docs/"):
        return root / path_part
    return source.parent / path_part


def _broken_links(root: Path, files: list[Path]) -> list[str]:
    errors: list[str] = []
    for source in files:
        try:
            text = source.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for raw_target in _LINK_RE.findall(text):
            target = raw_target.strip().split(maxsplit=1)[0].strip("<>")
            if target.startswith("help://"):
                parsed = urlparse(target)
                topic_id = parsed.path.strip("/") if parsed.netloc == "topic" else (parsed.netloc or parsed.path).strip("/")
                if topic_id and topic_id not in builtin_help_topics():
                    try:
                        source_label = source.relative_to(root).as_posix()
                    except ValueError:
                        source_label = str(source)
                    errors.append(f"broken Help topic link: {source_label} -> {raw_target}")
                continue
            resolved = _resolve_link(root, source, raw_target)
            if resolved is None:
                continue
            if not resolved.exists():
                try:
                    source_label = source.relative_to(root).as_posix()
                except ValueError:
                    source_label = str(source)
                errors.append(f"broken documentation link: {source_label} -> {raw_target}")
    return errors




def _runtime_help_currentness_errors(docs: Path, runtime_paths: set[str]) -> list[str]:
    """Reject known stale UI/history language from current runtime Help."""

    stale = {
        "bottom-panel content": "removed bottom-panel UI",
        "bottom panel content": "removed bottom-panel UI",
        "Notes for alpha 1.1.185": "historical alpha shortcut note",
        "Help > Settings diagnostics": "pre-1.2.70 diagnostic menu entry",
        "Help > DisplayGeometry cache status": "pre-1.2.70 diagnostic menu entry",
        "Help > C++ acceleration status": "pre-1.2.70 diagnostic menu entry",
        "厳密GTO評価は今後": "obsolete pre-exact-GTO capability statement",
    }
    errors: list[str] = []
    for rel in sorted(runtime_paths):
        if not rel.startswith("user/") or not rel.endswith(".md"):
            continue
        path = docs / rel
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8")
        for phrase, reason in stale.items():
            if phrase.casefold() in content.casefold():
                errors.append(f"stale runtime Help ({reason}): docs/{rel}: {phrase}")
    return errors

def audit(root: Path) -> list[str]:
    root = Path(root).resolve()
    docs = canonical_docs_root(root)
    errors: list[str] = []

    current = set(current_doc_paths(root))
    for rel in sorted(current):
        if not (docs / rel).is_file():
            errors.append(f"missing current document: docs/{rel}")

    archive_prefixes = tuple(prefix.rstrip("/") + "/" for prefix in archive_roots(root))
    for rel in sorted(current):
        if rel.startswith(archive_prefixes):
            errors.append(f"archive document listed as current: docs/{rel}")

    actual_current = _current_inventory(docs, current)
    for rel in sorted(actual_current - current):
        errors.append(f"current document is not registered in manifest: docs/{rel}")

    release_required = set(required_release_paths(root))
    for rel in sorted(release_required - current):
        errors.append(f"release-required document is not registered as current: docs/{rel}")

    runtime = set(runtime_help_paths(root))
    errors.extend(_runtime_help_currentness_errors(docs, runtime))
    topic_paths = {topic.relative_path for topic in builtin_help_topics().values()}
    if runtime != topic_paths:
        errors.append(
            "runtime Help manifest/registry mismatch: "
            f"manifest_only={sorted(runtime-topic_paths)} registry_only={sorted(topic_paths-runtime)}"
        )

    _ok, package_errors = check_packaged_docs(root)
    errors.extend(package_errors)

    markdown_sources = [docs / rel for rel in sorted(current) if rel.endswith(".md") and (docs / rel).is_file()]
    if (root / "README.md").is_file():
        markdown_sources.append(root / "README.md")
    errors.extend(_broken_links(root, markdown_sources))
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit Molevia documentation structure.")
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    args = parser.parse_args()
    errors = audit(args.root)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        raise SystemExit(1)
    print("documentation audit OK")


if __name__ == "__main__":
    main()
