from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_pyproject_has_pip_installable_metadata() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    assert data["build-system"]["build-backend"] == "setuptools.build_meta"
    project = data["project"]
    assert project["name"] == "molevia"
    assert "version" in project["dynamic"]
    assert project["requires-python"].startswith(">=")
    assert project["scripts"]["molevia-cli"] == "molecule_editor.app:main"
    assert project["scripts"]["molecular-editor-cli"] == "molecule_editor.app:main"
    assert not project.get("gui-scripts")
    assert "PySide6>=6.7" in project["dependencies"]
    assert "vtk>=9.3" in project["dependencies"]
    assert "Development Status :: 4 - Beta" in project["classifiers"]


def test_package_version_is_pep440_beta_while_app_label_remains_beta() -> None:
    from molecule_editor.version import APP_VERSION_LABEL, PACKAGE_VERSION

    assert APP_VERSION_LABEL == "beta 2.0.0"
    assert PACKAGE_VERSION == "2.0.0"
    assert re.fullmatch(r"\d+\.\d+\.\d+", PACKAGE_VERSION)


def test_package_runtime_data_roots_exist() -> None:
    assert (ROOT / "molecule_editor" / "element_config.json").is_file()
    assert (ROOT / "molecule_editor" / "functional_groups.json").is_file()
    assert (ROOT / "molecule_editor" / "assets" / "icons" / "catalog.json").is_file()
    assert (ROOT / "molecule_editor" / "docs" / "user" / "quick_start.md").is_file()


def test_help_topics_can_use_packaged_docs_root() -> None:
    from molecule_editor.core.help_topics import read_help_topic

    text = read_help_topic("quick_start", root=ROOT / "molecule_editor" / "docs")
    assert "Quick" in text or "quick" in text.lower() or "Molevia" in text


def test_pypi_packaging_check_only_validates_current_tree() -> None:
    from tools.build_pypi_package import validate_pypi_metadata

    validate_pypi_metadata(ROOT)
