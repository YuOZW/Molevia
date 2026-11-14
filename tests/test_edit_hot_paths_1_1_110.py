from __future__ import annotations

from molecule_editor.core.edit_history import (
    GeometryEditHistory,
    current_differs_from_snapshot,
    current_matches_snapshot,
    make_snapshot,
)
from molecule_editor.core.fragment_templates import builtin_fragment_templates
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.gui.builder_controller import BuilderController


def _methane() -> Molecule:
    return Molecule(
        "methane",
        "",
        [
            Atom("C", 0.0, 0.0, 0.0),
            Atom("H", 1.09, 0.0, 0.0),
            Atom("H", -0.36, 1.03, 0.0),
            Atom("H", -0.36, -0.52, 0.89),
            Atom("H", -0.36, -0.52, -0.89),
        ],
        [Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4)],
    )


def test_current_snapshot_comparison_matches_snapshot_semantics() -> None:
    mol = _methane()
    snapshot = make_snapshot(mol)

    assert current_matches_snapshot(mol, snapshot) is True
    assert current_differs_from_snapshot(mol, snapshot) is False

    mol.atoms[1].x += 0.1

    assert current_matches_snapshot(mol, snapshot) is False
    assert current_differs_from_snapshot(mol, snapshot) is True


def test_builder_add_atom_uses_single_snapshot_for_changed_check(monkeypatch) -> None:
    import molecule_editor.gui.builder_controller as builder_module

    mol = Molecule("carbon", "", [Atom("C", 0.0, 0.0, 0.0)], [])
    history = GeometryEditHistory()
    controller = BuilderController(history)
    real_make_snapshot = builder_module.make_snapshot
    calls = {"count": 0}

    def counted_make_snapshot(*args, **kwargs):  # noqa: ANN001
        calls["count"] += 1
        return real_make_snapshot(*args, **kwargs)

    monkeypatch.setattr(builder_module, "make_snapshot", counted_make_snapshot)

    assert controller.add_atom(mol, "H", anchor_atom_index=0) is True

    assert calls["count"] == 1
    assert len(history.undo[id(mol)]) == 1


def test_fragment_attach_with_history_reuses_before_snapshot(monkeypatch) -> None:
    import molecule_editor.core.fragment_attach as fragment_module

    mol = _methane()
    history = GeometryEditHistory()
    template = builtin_fragment_templates()["hydroxy"]
    real_make_snapshot = fragment_module.make_snapshot
    calls = {"count": 0}

    def counted_make_snapshot(*args, **kwargs):  # noqa: ANN001
        calls["count"] += 1
        return real_make_snapshot(*args, **kwargs)

    monkeypatch.setattr(fragment_module, "make_snapshot", counted_make_snapshot)

    result = fragment_module.attach_fragment_with_history(mol, 0, template, history)

    assert result.changed is True
    assert calls["count"] == 1
    assert len(history.undo[id(mol)]) == 1
