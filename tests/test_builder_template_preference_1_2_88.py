from __future__ import annotations

import json
from pathlib import Path

from molecule_editor.core.builder_preferences import resolve_builder_template_path
from molecule_editor.config.constants import DEFAULT_FUNCTIONAL_GROUP_CONFIG_PATH


def test_builder_template_preference_uses_valid_custom_json(tmp_path: Path) -> None:
    path = tmp_path / "custom_groups.json"
    path.write_text(json.dumps({"groups": [{"id": "custom", "name": "Custom", "atoms": [{"symbol": "C"}], "bonds": []}]}), encoding="utf-8")
    assert resolve_builder_template_path(str(path)) == path


def test_builder_template_preference_falls_back_for_missing_or_invalid_path(tmp_path: Path) -> None:
    assert resolve_builder_template_path(str(tmp_path / "missing.json")) == DEFAULT_FUNCTIONAL_GROUP_CONFIG_PATH
    invalid = tmp_path / "invalid.json"
    invalid.write_text("{not json", encoding="utf-8")
    assert resolve_builder_template_path(str(invalid)) == DEFAULT_FUNCTIONAL_GROUP_CONFIG_PATH


def test_structure_builder_consumes_builder_template_preference() -> None:
    source = Path("molecule_editor/gui/main_window.py").read_text(encoding="utf-8")
    builder = Path("molecule_editor/gui/structure_builder.py").read_text(encoding="utf-8")
    assert "template_path=" in source
    assert "resolve_builder_template_path" in builder
