from __future__ import annotations

import ast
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


def _main_window_action_icon_map() -> dict[str, str]:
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


def _registered_icon_ids() -> set[str]:
    module = ast.parse(REGISTRY.read_text(encoding="utf-8"))
    ids: set[str] = set()
    for node in ast.walk(module):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_spec":
            if node.args and isinstance(node.args[0], ast.Constant):
                ids.add(str(node.args[0].value))
    return ids


def test_refreshed_builder_icons_are_registered() -> None:
    registered = _registered_icon_ids()
    assert REQUESTED_ICON_IDS <= registered


def test_builder_toolbar_actions_use_specific_refreshed_icons() -> None:
    icon_map = _main_window_action_icon_map()
    assert icon_map["edit_mode_action"] == "edit_mode"
    assert icon_map["structure_builder_action"] == "structure_builder"
    assert icon_map["builder_delete_atom_action"] == "atom_delete"
    assert icon_map["builder_valence_up_action"] == "valence_up"
    assert icon_map["builder_valence_down_action"] == "valence_down"
    assert icon_map["quick_clean_action"] == "quick_clean"


def test_refreshed_builder_svg_assets_use_modern_icon_style() -> None:
    for icon_id in REQUESTED_ICON_IDS:
        for theme in ("light",):
            path = ICONS / theme / "build" / f"{icon_id}.svg"
            assert path.exists(), path
            text = path.read_text(encoding="utf-8")
            root = ET.fromstring(text)
            assert root.tag.endswith("svg")
            assert root.attrib.get("width") or root.attrib.get("viewBox")
            assert root.attrib.get("height") or root.attrib.get("viewBox")
            assert "<text" not in text
