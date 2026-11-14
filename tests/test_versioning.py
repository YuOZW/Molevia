from __future__ import annotations

import subprocess
import sys


def test_current_version_metadata_is_consistent() -> None:
    from molecule_editor.version import APP_DISPLAY_NAME, APP_RELEASE_CHANNEL, APP_VERSION, APP_VERSION_LABEL, PACKAGE_VERSION, VERSION_SLUG, __version__

    assert APP_RELEASE_CHANNEL == "beta"
    assert APP_VERSION.count(".") == 2
    assert APP_VERSION_LABEL == f"beta {APP_VERSION}"
    assert APP_DISPLAY_NAME == f"Molevia beta {APP_VERSION}"
    assert VERSION_SLUG == f"beta_{APP_VERSION}"
    assert __version__ == APP_VERSION_LABEL
    assert PACKAGE_VERSION == APP_VERSION


def test_bump_version_check_reports_current_version() -> None:
    result = subprocess.run(
        [sys.executable, "tools/bump_version.py", "--check"],
        check=True,
        capture_output=True,
        text=True,
    )
    from molecule_editor.version import APP_RELEASE_CHANNEL, APP_VERSION

    assert result.stdout.strip() == f"{APP_RELEASE_CHANNEL} {APP_VERSION}"


def test_next_patch_version() -> None:
    from molecule_editor.version import next_patch_version

    assert next_patch_version("1.3.30") == "1.3.31"
