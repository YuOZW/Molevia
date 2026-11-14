from __future__ import annotations

from pathlib import Path


def test_calculation_browser_exposes_multidataset_cube_selector() -> None:
    source = (Path(__file__).resolve().parents[1] / "molecule_editor/gui/calculation_browser/tool_area.py").read_text(encoding="utf-8")

    assert '"cube_dataset_selector"' in source
    assert "def _activate_cube_dataset" in source
    assert "select_cube_dataset(mol, int(dataset_index))" in source
    assert 'f"MO {dataset_ids[index]}"' in source
