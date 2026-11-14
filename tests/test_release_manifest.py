import json
import subprocess
import sys
from pathlib import Path

from molecule_editor.version import APP_VERSION, APP_VERSION_LABEL

ROOT = Path(__file__).resolve().parents[1]


def test_build_release_skip_tests_writes_manifest(tmp_path) -> None:
    out = tmp_path / f"Molevia_beta_{APP_VERSION}_check.zip"
    subprocess.run(
        [sys.executable, "tools/build_release.py", "--skip-tests", "--out", str(out)],
        cwd=str(ROOT),
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    manifest = out.with_suffix(".manifest.json")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert data["artifact"] == out.name
    assert len(data["sha256"]) == 64
    assert data["app_version"] == APP_VERSION_LABEL
    assert data["checks_run"] == [
        "release_tree_validation",
        "documentation_audit",
        "runtime_help_sync",
    ]
    assert "pytest" not in data["checks_run"]
    assert "tools/gui_refactor_check.py" not in data["checks_run"]
    assert "stage" not in data
    assert "docs/index.md" in data.get("required_docs", [])
    assert "docs/developer/architecture.md" in data.get("required_docs", [])
    assert f"docs/releases/{'.'.join(APP_VERSION.split('.')[:2])}/{APP_VERSION}.md" in data.get("required_docs", [])
    assert data.get("runtime_help_count") == 17
    assert data.get("architecture_line_targets", {}).get("molecule_editor/gui/structure_builder.py") == 1500
    assert data.get("architecture_line_targets", {}).get("molecule_editor/gui/molecule_view.py") == 1600
