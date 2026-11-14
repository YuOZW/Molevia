from __future__ import annotations

import numpy as np
import pytest

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.overlay import create_overlay_molecule, validate_overlay_correspondence


def _mol(name: str, symbols: list[str], coords: list[tuple[float, float, float]]) -> Molecule:
    return Molecule(name=name, path="", atoms=[Atom(sym, *xyz) for sym, xyz in zip(symbols, coords)], bonds=[])


def test_correspondence_requires_three_unique_in_range_atoms() -> None:
    ref = _mol("ref", ["C", "N", "O", "H"], [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)])
    mob = _mol("mob", ["C", "N", "O", "H"], [(1, 1, 0), (2, 1, 0), (1, 2, 0), (1, 1, 1)])

    assert not validate_overlay_correspondence(ref, mob, [0, 1], [0, 1]).valid
    dup = validate_overlay_correspondence(ref, mob, [0, 1, 1], [0, 1, 2])
    assert any("重複" in msg for msg in dup.errors)
    out = validate_overlay_correspondence(ref, mob, [0, 1, 9], [0, 1, 2])
    assert any("範囲外" in msg for msg in out.errors)


def test_element_mismatch_and_nearly_collinear_are_warnings_not_errors() -> None:
    ref = _mol("ref", ["C", "N", "O"], [(0, 0, 0), (1, 0, 0), (2, 0, 0)])
    mob = _mol("mob", ["C", "O", "O"], [(0, 0, 0), (0, 1, 0), (0, 2, 0)])
    result = validate_overlay_correspondence(ref, mob, [0, 1, 2], [0, 1, 2])
    assert result.valid
    assert any("対応元素" in msg for msg in result.warnings)
    assert sum("一直線" in msg for msg in result.warnings) == 2


def test_manual_pair_uses_ordered_viewport_correspondence_in_core() -> None:
    ref = _mol("ref", ["C", "N", "O", "F"], [(0, 0, 0), (2, 0, 0), (0, 1, 0), (0, 0, 3)])
    # Rotate 90 deg around z and translate, while keeping atom identities.
    coords = np.asarray([a.pos() for a in ref.atoms], dtype=float)
    rot = np.asarray([[0, -1, 0], [1, 0, 0], [0, 0, 1]], dtype=float)
    shifted = coords @ rot + np.asarray([4.0, -2.0, 1.5])
    mob = _mol("mob", ["C", "N", "O", "F"], [tuple(v) for v in shifted])

    # Deliberately non-index order: this is the order selected in the viewport.
    ref_ids = [2, 0, 3, 1]
    mob_ids = [2, 0, 3, 1]
    overlay, results = create_overlay_molecule([ref, mob], align_to_first=True, manual_pair=(ref_ids, mob_ids))

    assert overlay.metadata["overlay_view"] is True
    assert results[0]["reference_atoms"] == ref_ids
    assert results[0]["mobile_atoms"] == mob_ids
    assert results[0]["matched_atoms"] == 4
    assert results[0]["rmsd"] == pytest.approx(0.0, abs=1e-9)


def test_core_rejects_duplicate_manual_pair_even_if_called_without_gui() -> None:
    ref = _mol("ref", ["C", "N", "O"], [(0, 0, 0), (1, 0, 0), (0, 1, 0)])
    mob = _mol("mob", ["C", "N", "O"], [(0, 0, 1), (1, 0, 1), (0, 1, 1)])
    with pytest.raises(ValueError, match="重複"):
        create_overlay_molecule([ref, mob], align_to_first=True, manual_pair=([0, 0, 2], [0, 1, 2]))
