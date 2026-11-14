from __future__ import annotations

import numpy as np
import pytest

from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal import packing
from molecule_editor.crystal.packing import build_display_molecule, build_selected_complete_molecules


def _identity():
    return SymmetryOperation(1, np.eye(3), np.zeros(3), "x,y,z")


def _crystal(name: str, a: float, sites: list[tuple[str, str, tuple[float, float, float]]]) -> CrystalStructure:
    return CrystalStructure(
        name=name,
        path="",
        cell=UnitCell.from_parameters(a, 10.0, 10.0, 90.0, 90.0, 90.0),
        sites_asym=[CrystalSite(label=label, element=element, frac=np.asarray(frac, dtype=float)) for label, element, frac in sites],
        symmetry_ops=[_identity()],
    )


def test_selected_complete_molecule_handles_boundary_split_quickly():
    crystal = _crystal("split", 10.0, [("C1", "C", (0.95, 0.5, 0.5)), ("C2", "C", (0.05, 0.5, 0.5))])
    source = build_display_molecule(crystal, "asymmetric")

    completed = build_selected_complete_molecules(source, [0])

    assert len(completed.atoms) == 2
    diag = completed.metadata.get("crystal_completion_diagnostics") or {}
    assert diag.get("bounded") is True
    assert diag.get("padding") == 2
    assert diag.get("algorithm") == "single_pass_components"


def test_selected_complete_molecule_aborts_periodic_network():
    crystal = _crystal("chain", 1.45, [("C1", "C", (0.0, 0.5, 0.5))])
    source = build_display_molecule(crystal, "asymmetric")

    with pytest.raises(ValueError, match="無限連結構造|探索境界"):
        build_selected_complete_molecules(source, [0])


def test_selected_complete_molecule_stays_at_clicked_wrapped_unit_cell_image():
    # A symmetry operation can produce an unwrapped coordinate outside the unit
    # cell.  The unit-cell display wraps it back into the visible cell, so the
    # completion seed must be matched by the displayed coordinate rather than by
    # the raw symmetry/cell-shift tuple alone.
    shifted_op = SymmetryOperation(1, np.eye(3), np.asarray([1.0, 0.0, 0.0]), "x+1,y,z")
    crystal = CrystalStructure(
        name="wrapped_seed",
        path="",
        cell=UnitCell.from_parameters(10.0, 10.0, 10.0, 90.0, 90.0, 90.0),
        sites_asym=[CrystalSite(label="C1", element="C", frac=np.asarray([0.2, 0.5, 0.5], dtype=float))],
        symmetry_ops=[shifted_op],
    )
    source = build_display_molecule(crystal, "unit_cell")

    assert len(source.atoms) == 1
    assert source.atoms[0].x == pytest.approx(2.0)

    completed = build_selected_complete_molecules(source, [0])

    assert len(completed.atoms) == 1
    assert completed.atoms[0].x == pytest.approx(source.atoms[0].x)
    assert completed.atoms[0].y == pytest.approx(source.atoms[0].y)
    records = completed.metadata.get("crystal_selected_seed_records") or []
    assert records[0].get("display_cell_shift") == (0, 0, 0)
    assert records[0].get("anchor_cell_shift") == (-1, 0, 0)


def test_selected_complete_molecule_keeps_clicked_unit_cell_frame():
    crystal = _crystal("split_cell", 10.0, [("C1", "C", (0.95, 0.5, 0.5)), ("C2", "C", (0.05, 0.5, 0.5))])
    source = build_display_molecule(crystal, "unit_cell")

    completed = build_selected_complete_molecules(source, [0])

    assert len(completed.atoms) == 2
    assert completed.metadata.get("crystal_cell_ranges") == ((0, 1), (0, 1), (0, 1))
    assert completed.metadata.get("crystal_completed_molecule_ranges") != completed.metadata.get("crystal_cell_ranges")


def test_complete_asymmetric_molecules_uses_bounded_completion_and_unit_cell_frame():
    crystal = _crystal("split_complete_asym", 10.0, [("C1", "C", (0.95, 0.5, 0.5)), ("C2", "C", (0.05, 0.5, 0.5))])

    completed = build_display_molecule(crystal, "complete_asymmetric_molecules")

    assert len(completed.atoms) == 2
    assert completed.metadata.get("crystal_cell_ranges") == ((0, 1), (0, 1), (0, 1))


def test_complete_asymmetric_molecules_does_not_expand_infinite_network_forever():
    crystal = _crystal("chain_complete_asym", 1.45, [("C1", "C", (0.0, 0.5, 0.5))])

    completed = build_display_molecule(crystal, "complete_asymmetric_molecules")

    assert len(completed.atoms) == 1
    assert completed.metadata.get("crystal_display_mode") == "complete_asymmetric_molecules"
    assert completed.metadata.get("crystal_cell_ranges") == ((0, 1), (0, 1), (0, 1))


def test_complete_asymmetric_molecules_reuses_one_component_analysis(monkeypatch):
    sites = [(f"C{i}", "C", (0.05 + 0.07 * i, 0.5, 0.5)) for i in range(10)]
    crystal = _crystal("many_asu_components", 100.0, sites)
    calls = 0
    original = packing._component_completion_analysis

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(packing, "_component_completion_analysis", counted)

    completed = packing.build_display_molecule(crystal, "complete_asymmetric_molecules")

    assert len(completed.atoms) == len(sites)
    assert calls == 1
