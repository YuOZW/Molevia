import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_source_release_excludes_pytest_work_directory(tmp_path) -> None:
    from tools.package_source import iter_files

    scratch = tmp_path / ".tmp_pytest"
    scratch.mkdir()
    (scratch / "active.log").write_text("test output", encoding="utf-8")
    source = tmp_path / "main.py"
    source.touch()
    assert list(iter_files(tmp_path)) == [source]


def test_build_release_check_only_validates_tree() -> None:
    result = subprocess.run(
        [sys.executable, "tools/build_release.py", "--check-only"],
        cwd=str(ROOT),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )

    assert "release tree OK" in result.stdout
    assert "default artifact" in result.stdout


def test_release_inputs_use_manifest_for_documentation() -> None:
    from molecule_editor.core.docs_manifest import required_release_paths, runtime_help_paths

    text = (ROOT / "tools" / "build_release.py").read_text(encoding="utf-8")
    assert "tools/package_windows.py" in text
    assert "required_release_paths" in text
    required = set(required_release_paths(ROOT))
    runtime_help = set(runtime_help_paths(ROOT))
    assert "developer/release/wheel_guard.md" in required
    assert "releases/2.1/2.1.0.md" in required
    assert "user/tutorials/cube_esp_surface.md" in runtime_help
    assert "user/tutorials/cube_esp_surface.md" not in required
