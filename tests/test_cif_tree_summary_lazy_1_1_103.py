from __future__ import annotations

from tests.test_tree_summary_lazy_1_1_103 import _DummyWindow, qapp
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui import main_window_file_actions as file_actions_module
from molecule_editor.gui.main_window_constants import SUMMARY_ROLE, TREE_SUMMARY_LAZY_ROLE


def _cif_block(name: str) -> Molecule:
    return Molecule(
        name=name,
        path="all.cif",
        atoms=[Atom("C", 0, 0, 0)],
        source_format="cif",
        metadata={"cif_data_block_name": name, "crystal_summary": {"name": name}},
    )


def test_cif_multiblock_child_summary_is_lazy(qapp, monkeypatch) -> None:  # noqa: ANN001
    window = _DummyWindow()
    calls = {"summary": 0}

    def fake_summary(mol):  # noqa: ANN001, ANN201
        calls["summary"] += 1
        return f"FULL CIF {mol.name}"

    monkeypatch.setattr(file_actions_module, "molecule_summary_text", fake_summary)

    window._add_file_group("all.cif", [_cif_block("a"), _cif_block("b")], activate=False)
    assert calls["summary"] == 0

    file_item = window.tree.topLevelItem(0)
    child = file_item.child(1)
    assert child.data(0, TREE_SUMMARY_LAZY_ROLE) == "molecule"
    assert "FULL CIF" not in str(child.data(0, SUMMARY_ROLE))

    assert window._resolve_tree_item_summary(child) == "FULL CIF b"
    assert calls["summary"] == 1
