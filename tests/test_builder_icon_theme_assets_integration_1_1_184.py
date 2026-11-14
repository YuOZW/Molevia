from __future__ import annotations

import ast
import json
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "molecule_editor" / "gui" / "icon_registry.py"
ICONS = ROOT / "molecule_editor" / "assets" / "icons"

REQUESTED_ICON_IDS = {
    "edit_mode",
    "structure_builder",
    "atom_delete",
    "valence_up",
    "valence_down",
    "quick_clean",
}

EXPECTED_ACTION_ICON_MAP = {
    "edit_mode_action": "edit_mode",
    "structure_builder_action": "structure_builder",
    "builder_delete_atom_action": "atom_delete",
    "builder_valence_up_action": "valence_up",
    "builder_valence_down_action": "valence_down",
    "quick_clean_action": "quick_clean",
}


def _action_icon_map() -> dict[str, str]:
    module = ast.parse(REGISTRY.read_text(encoding="utf-8"))
    for node in module.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id == "MAIN_WINDOW_ACTION_ICON_MAP" and isinstance(node.value, ast.Dict):
                return {
                    ast.literal_eval(key): ast.literal_eval(value)
                    for key, value in zip(node.value.keys, node.value.values)
                    if key is not None
                }
    raise AssertionError("MAIN_WINDOW_ACTION_ICON_MAP was not found")


def test_builder_icon_assets_catalog_and_action_map_are_consistent_1_1_184() -> None:
    catalog = json.loads((ICONS / "catalog.json").read_text(encoding="utf-8"))
    entries = {entry["icon_id"]: entry for entry in catalog}
    assert REQUESTED_ICON_IDS <= set(entries)

    for icon_id in REQUESTED_ICON_IDS:
        entry = entries[icon_id]
        assert entry["category"] == "build"
        for theme in ("light",):
            asset = ICONS / theme / "build" / f"{icon_id}.svg"
            assert asset.exists(), asset
            text = asset.read_text(encoding="utf-8")
            root = ET.fromstring(text)
            assert root.tag.endswith("svg")
            assert root.attrib.get("width") or root.attrib.get("viewBox")
            assert root.attrib.get("height") or root.attrib.get("viewBox")
            assert "<text" not in text
            assert entry[theme].endswith(f"/{theme}/build/{icon_id}.svg")

    action_map = _action_icon_map()
    for action_name, icon_id in EXPECTED_ACTION_ICON_MAP.items():
        assert action_map[action_name] == icon_id
