from __future__ import annotations

import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("optimize_functional_groups", ROOT / "tools" / "optimize_functional_groups.py")
assert _SPEC is not None and _SPEC.loader is not None
tool = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(tool)


def test_default_config_path_targets_the_checkout() -> None:
    assert tool.DEFAULT_CONFIG_PATH == ROOT / "molecule_editor" / "functional_groups.json"


def test_optimize_functional_groups_updates_coordinates_and_preserves_metadata() -> None:
    data = {
        "version": 3,
        "groups": [
            {
                "id": "water_like",
                "name": "Water-like",
                "custom": {"keep": True},
                "atoms": [
                    {"symbol": "O", "x": 0.0, "y": 0.0, "z": 0.0},
                    {"symbol": "H", "x": 0.1, "y": 0.0, "z": 0.0},
                    {"symbol": "H", "x": 0.0, "y": 0.1, "z": 0.0},
                ],
                "bonds": [{"i": 0, "j": 1, "order": 1}, {"i": 0, "j": 2, "order": 1}],
            }
        ],
    }

    summaries = tool.optimize_functional_groups(data, refinement="builtin")

    assert summaries == [("water_like", "internal")]
    assert data["groups"][0]["custom"] == {"keep": True}
    assert data["groups"][0]["atoms"][1]["x"] > 0.1


def test_write_json_atomically_writes_readable_json(tmp_path: Path) -> None:
    path = tmp_path / "functional_groups.json"
    data = {"version": 3, "groups": []}

    tool.write_json_atomically(path, data)

    assert json.loads(path.read_text(encoding="utf-8")) == data
    assert not path.with_suffix(".json.tmp").exists()
