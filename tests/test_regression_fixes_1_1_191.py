from __future__ import annotations

from pathlib import Path

from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.molden import read_molden_all
from molecule_editor.settings import DEFAULT_SETTINGS_REGISTRY

ROOT = Path(__file__).resolve().parents[1]


def test_file_loader_keeps_parser_progress_constructor_static_contract_1_1_191() -> None:
    text = (ROOT / "molecule_editor" / "gui" / "file_loader.py").read_text(encoding="utf-8")
    assert "document_load_options_from_preferences(" in text
    assert "auto_bond_order_inference=self.auto_bond_order_inference" in text


def test_molden_reader_accepts_document_load_options_1_1_191() -> None:
    path = ROOT / "tests" / "fixtures" / "molden" / "water_minimal.molden"
    mols = read_molden_all(str(path), DocumentLoadOptions(auto_bond_order_inference="off"))
    assert len(mols) == 1
    assert mols[0].source_format == "molden"


def test_auto_bond_order_setting_is_documented_and_invalidates_geometry_1_1_191() -> None:
    definition = DEFAULT_SETTINGS_REGISTRY.get("visual.auto_bond_order_inference")
    assert definition.invalidates == frozenset({"geometry"})
    docs = (ROOT / "docs" / "reference" / "settings" / "settings_registry.md").read_text(encoding="utf-8")
    assert "`visual.auto_bond_order_inference`" in docs
    assert "結合次数の自動判定" in docs
