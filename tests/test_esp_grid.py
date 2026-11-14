import numpy as np

from molecule_editor.core.chem_annotations import set_formal_charge
from molecule_editor.core.esp_grid import EspGridOptions, atom_charges_for_esp, evaluate_point_charge_esp_grid
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.orbital_grid import GridSpec


def test_esp_auto_uses_available_atom_charges():
    mol = Molecule("ion", "", [Atom("N", 0, 0, 0), Atom("H", 1, 0, 0)])
    set_formal_charge(mol, 0, 1)
    charges, source = atom_charges_for_esp(mol, "auto")
    assert source == "atom_charge"
    assert charges.tolist() == [1.0, 0.0]


def test_esp_explicit_formal_charge_source():
    mol = Molecule("ion", "", [Atom("N", 0, 0, 0), Atom("H", 1, 0, 0)])
    set_formal_charge(mol, 0, 1)
    charges, source = atom_charges_for_esp(mol, "formal_charge")
    assert source == "formal_charge"
    assert charges.tolist() == [1.0, 0.0]


def test_point_charge_esp_grid_generation_is_finite():
    mol = Molecule("dipole", "", [Atom("H", -0.5, 0, 0, charge=1.0), Atom("Cl", 0.5, 0, 0, charge=-1.0)])
    spec = GridSpec(spacing=0.5, padding=0.5, max_axis_points=8, normalize=False)
    result = evaluate_point_charge_esp_grid(mol, spec=spec, options=EspGridOptions(charge_source="atom_charge", softening=0.25))
    assert result.grid.dimensions[0] >= 3
    assert np.all(np.isfinite(result.grid.values))
    assert result.scalar_range[0] < result.scalar_range[1]
