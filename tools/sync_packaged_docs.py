from __future__ import annotations

"""Generate the packaged runtime Help tree from canonical docs/."""

import argparse
import filecmp
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from molecule_editor.core.docs_manifest import canonical_docs_root, packaged_docs_root, runtime_help_paths


def expected_files(root: Path) -> dict[str, Path]:
    source = canonical_docs_root(root)
    return {rel: source / rel for rel in runtime_help_paths(root)}


def check_packaged_docs(root: Path) -> tuple[bool, list[str]]:
    destination = packaged_docs_root(root)
    expected = expected_files(root)
    errors: list[str] = []
    for rel, source in expected.items():
        target = destination / rel
        if not source.is_file():
            errors.append(f"missing canonical Help: docs/{rel}")
        elif not target.is_file():
            errors.append(f"missing packaged Help: molecule_editor/docs/{rel}")
        elif not filecmp.cmp(source, target, shallow=False):
            errors.append(f"packaged Help differs from canonical: {rel}")
    actual = {
        path.relative_to(destination).as_posix()
        for path in destination.rglob("*.md")
        if path.is_file()
    } if destination.exists() else set()
    extra = sorted(actual - set(expected))
    for rel in extra:
        errors.append(f"unexpected packaged Help: molecule_editor/docs/{rel}")
    return not errors, errors


def sync_packaged_docs(root: Path) -> None:
    root = Path(root).resolve()
    destination = packaged_docs_root(root)
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True, exist_ok=True)
    for rel, source in expected_files(root).items():
        if not source.is_file():
            raise FileNotFoundError(source)
        target = destination / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync Molevia packaged runtime Help from canonical docs/.")
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        ok, errors = check_packaged_docs(args.root)
        if not ok:
            for error in errors:
                print(error, file=sys.stderr)
            raise SystemExit(1)
        print("packaged docs are synchronized")
        return
    sync_packaged_docs(args.root)
    print(f"synchronized {len(runtime_help_paths(args.root))} runtime Help documents")


if __name__ == "__main__":
    main()
