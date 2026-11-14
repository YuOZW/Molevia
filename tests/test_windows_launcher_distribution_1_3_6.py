from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_native_launcher_is_used_instead_of_gui_scripts() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert not project.get("gui-scripts")
    setup = (ROOT / "setup.py").read_text(encoding="utf-8")
    assert "class MoleviaBuildScripts" in setup
    assert 'scripts=["launcher/windows/MoleviaLauncher.cpp"]' in setup
    assert "build_winpython_launcher.py" in setup


def test_launcher_discovers_pythonw_without_winpython_absolute_path() -> None:
    text = (ROOT / "launcher/windows/MoleviaLauncher.cpp").read_text(encoding="utf-8")
    assert 'L"pythonw.exe"' in text
    assert 'L"python"' in text
    assert "CreateProcessW" in text
    assert 'MOLEVIA_LAUNCHER_PATH' in text
    assert "WPy64" not in text
    assert "C:\\GitHub_repository" not in text


def test_launcher_build_embeds_existing_molevia_icon() -> None:
    text = (ROOT / "tools/build_winpython_launcher.py").read_text(encoding="utf-8")
    assert "molevia_icon_light_noframe.ico" in text
    assert 'RESOURCE_ID = 1' in text
    assert 'ICON "Molevia.ico"' in text
    assert 'rc.exe' in text


def test_taskbar_metadata_points_back_to_native_launcher() -> None:
    from molecule_editor.gui.windows_taskbar import APP_USER_MODEL_ID, build_taskbar_metadata

    launcher = ROOT / "fake" / "Molevia.exe"
    metadata = build_taskbar_metadata(launcher)
    assert metadata is not None
    assert metadata["app_id"] == APP_USER_MODEL_ID == "Molevia.MoleculeEditor"
    assert metadata["relaunch_command"] == f'"{launcher}"'
    assert metadata["icon_resource"] == f"{launcher},-1"
