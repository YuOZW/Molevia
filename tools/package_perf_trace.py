from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import shutil
import sys


def _default_root() -> Path:
    return Path.cwd() / "molevia_perf_traces"


def _session_dirs(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    return sorted([p for p in root.iterdir() if p.is_dir() and p.name.startswith("session_")], key=lambda p: p.stat().st_mtime)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Package Molevia performance trace files into a ZIP archive.")
    parser.add_argument("session", nargs="?", help="Trace session directory. Defaults to the newest session under --root.")
    parser.add_argument("--root", default=str(_default_root()), help="Root directory that contains session_* trace folders.")
    parser.add_argument("--output", default="", help="Output ZIP path. Defaults to molevia_perf_trace_<timestamp>.zip in the current directory.")
    return parser.parse_args(argv)


def package_trace(session: Path, output: Path) -> Path:
    if not session.is_dir():
        raise FileNotFoundError(f"Trace session directory not found: {session}")
    output = output.with_suffix(".zip") if output.suffix.lower() != ".zip" else output
    if output.exists():
        output.unlink()
    base_name = str(output.with_suffix(""))
    archive = shutil.make_archive(base_name, "zip", root_dir=session.parent, base_dir=session.name)
    return Path(archive)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = Path(args.root).expanduser()
    if args.session:
        session = Path(args.session).expanduser()
    else:
        sessions = _session_dirs(root)
        if not sessions:
            print(f"No Molevia performance trace sessions found under: {root}", file=sys.stderr)
            return 2
        session = sessions[-1]
    if args.output:
        output = Path(args.output).expanduser()
    else:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output = Path.cwd() / f"molevia_perf_trace_{stamp}.zip"
    archive = package_trace(session, output)
    print(str(archive))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
