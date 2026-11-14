from __future__ import annotations

import argparse
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
VERSION_FILE = PROJECT_ROOT / "molecule_editor" / "version.py"
_VERSION_RE = re.compile(r'APP_VERSION\s*=\s*"(\d+)\.(\d+)\.(\d+)"')
_CHANNEL_RE = re.compile(r'APP_RELEASE_CHANNEL\s*=\s*"([^"]+)"')


def read_version() -> tuple[str, str]:
    text = VERSION_FILE.read_text(encoding="utf-8")
    version_match = _VERSION_RE.search(text)
    channel_match = _CHANNEL_RE.search(text)
    if not version_match:
        raise RuntimeError(f"APP_VERSION not found in {VERSION_FILE}")
    channel = channel_match.group(1) if channel_match else "alpha"
    return channel, ".".join(version_match.groups())


def bump_patch(version: str) -> str:
    major, minor, patch = (int(part) for part in version.split("."))
    return f"{major}.{minor}.{patch + 1}"


def set_version(new_version: str) -> tuple[str, str]:
    channel, old_version = read_version()
    if not re.fullmatch(r"\d+\.\d+\.\d+", new_version):
        raise ValueError("Version must be MAJOR.MINOR.PATCH, for example 1.1.2")
    text = VERSION_FILE.read_text(encoding="utf-8")
    text = _VERSION_RE.sub(f'APP_VERSION = "{new_version}"', text, count=1)
    VERSION_FILE.write_text(text, encoding="utf-8")
    return old_version, new_version


def main() -> None:
    parser = argparse.ArgumentParser(description="Read or bump Molevia's alpha semantic version.")
    parser.add_argument("--check", action="store_true", help="Print the current version and exit.")
    parser.add_argument("--set", dest="set_version", help="Set an explicit MAJOR.MINOR.PATCH version.")
    args = parser.parse_args()

    channel, current = read_version()
    if args.check:
        print(f"{channel} {current}")
        return
    target = args.set_version or bump_patch(current)
    old, new = set_version(target)
    print(f"{channel} {old} -> {channel} {new}")


if __name__ == "__main__":
    main()
