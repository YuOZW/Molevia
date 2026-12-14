from __future__ import annotations

APP_NAME = "Molevia"
APP_RELEASE_CHANNEL = "beta"
APP_VERSION = "2.1.10"
# Wheel/distribution version follows the application numeric version directly.
# The user-facing release channel remains part of APP_VERSION_LABEL.
PACKAGE_VERSION = APP_VERSION
APP_VERSION_LABEL = f"{APP_RELEASE_CHANNEL} {APP_VERSION}"
APP_DISPLAY_NAME = f"{APP_NAME} {APP_VERSION_LABEL}"
VERSION_SLUG = f"{APP_RELEASE_CHANNEL}_{APP_VERSION}"
__version__ = APP_VERSION_LABEL


def next_patch_version(version: str = APP_VERSION) -> str:
    major, minor, patch = (int(part) for part in version.split("."))
    return f"{major}.{minor}.{patch + 1}"
