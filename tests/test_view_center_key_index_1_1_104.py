from __future__ import annotations

from dataclasses import dataclass, field

from molecule_editor.gui.view_center_index import build_view_center_key_index


@dataclass
class DummyMolecule:
    metadata: dict[str, str] = field(default_factory=dict)


def _key(mol: DummyMolecule) -> str:
    return str(mol.metadata.get("view_center_key", ""))


def test_build_view_center_key_index_groups_shared_file_keys() -> None:
    a = DummyMolecule({"view_center_key": "file:a#1"})
    b = DummyMolecule({"view_center_key": "file:a#1"})
    c = DummyMolecule({"view_center_key": "file:b#1"})

    index = build_view_center_key_index([a, b, c], _key)

    assert index["file:a#1"] == [a, b]
    assert index["file:b#1"] == [c]


def test_build_view_center_key_index_ignores_empty_or_bad_keys() -> None:
    good = DummyMolecule({"view_center_key": "file:a#1"})
    empty = DummyMolecule({"view_center_key": ""})

    def key_func(mol: DummyMolecule) -> str:
        if mol is empty:
            raise ValueError("bad metadata")
        return _key(mol)

    index = build_view_center_key_index([good, empty], key_func)

    assert index == {"file:a#1": [good]}
