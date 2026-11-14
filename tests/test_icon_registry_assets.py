from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "molecule_editor" / "gui" / "icon_registry.py"
ASSETS = ROOT / "molecule_editor" / "assets" / "icons"


def _icon_specs() -> list[tuple[str, str]]:
    text = REGISTRY.read_text(encoding="utf-8")
    seen: set[str] = set()
    specs: list[tuple[str, str]] = []
    for match in re.finditer(r'_spec\("([^"]+)",\s*"([^"]+)"', text):
        icon_id, category = match.group(1), match.group(2)
        if icon_id not in seen:
            specs.append((icon_id, category))
            seen.add(icon_id)
    return specs


def _main_window_icon_map() -> dict[str, str]:
    module = ast.parse(REGISTRY.read_text(encoding="utf-8"))
    for node in module.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id == "MAIN_WINDOW_ACTION_ICON_MAP" and isinstance(node.value, ast.Dict):
                return {
                    ast.literal_eval(k): ast.literal_eval(v)
                    for k, v in zip(node.value.keys, node.value.values)
                    if k is not None
                }
    raise AssertionError("MAIN_WINDOW_ACTION_ICON_MAP was not found")


def test_all_registered_svg_assets_exist_for_light_theme() -> None:
    specs = _icon_specs()
    assert specs
    missing: list[str] = []
    for icon_id, category in specs:
        for theme in ["light"]:
            path = ASSETS / theme / category / f"{icon_id}.svg"
            if not path.exists():
                missing.append(str(path.relative_to(ROOT)))
    assert not missing


def test_main_window_action_icon_map_uses_registered_icons() -> None:
    registered = {icon_id for icon_id, _category in _icon_specs()}
    icon_map = _main_window_icon_map()
    assert "open_action" in icon_map
    unknown = sorted(set(icon_map.values()) - registered)
    assert not unknown


def test_toolbar_icon_only_actions_have_registered_mappings() -> None:
    text = REGISTRY.read_text(encoding="utf-8")
    module = ast.parse(text)
    icon_only: set[str] = set()
    dangerous: set[str] = set()
    for node in module.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in {"ICON_ONLY_MAIN_TOOLBAR_ACTIONS", "DANGEROUS_OR_EXECUTION_ACTIONS"}:
                    values = {ast.literal_eval(elt) for elt in node.value.elts} if isinstance(node.value, ast.Set) else set()
                    if target.id == "ICON_ONLY_MAIN_TOOLBAR_ACTIONS":
                        icon_only = values
                    else:
                        dangerous = values
    icon_map = _main_window_icon_map()
    assert icon_only
    assert icon_only <= set(icon_map)
    assert icon_only.isdisjoint(dangerous)


def test_registered_svg_assets_are_self_contained_and_resolved() -> None:
    specs = _icon_specs()
    assert specs
    bad: list[str] = []
    for icon_id, category in specs:
        for theme in ["light"]:
            path = ASSETS / theme / category / f"{icon_id}.svg"
            text = path.read_text(encoding="utf-8")
            if "{%" in text or "{none}" in text or "{{" in text or "}}" in text:
                bad.append(str(path.relative_to(ROOT)))
            if 'href="http://' in text or 'href="https://' in text or "url(http" in text:
                bad.append(str(path.relative_to(ROOT)))
            if "<svg" not in text or "</svg>" not in text:
                bad.append(str(path.relative_to(ROOT)))
    assert not bad


def test_icon_catalog_preview_exists() -> None:
    preview = ROOT / "docs" / "assets" / "icon_catalog.png"
    assert preview.exists()
    assert preview.stat().st_size > 10_000


def test_icon_catalog_json_matches_registered_icons() -> None:
    import json

    catalog_path = ASSETS / "catalog.json"
    assert catalog_path.exists()
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    registered = {icon_id for icon_id, _category in _icon_specs()}
    assert {entry["icon_id"] for entry in catalog} == registered
