from __future__ import annotations

import numpy as np
import pytest

from molecule_editor.crystal import display_connectivity as connectivity
from molecule_editor.crystal.models import CrystalAtomInstance, CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.symmetry_images import flatten_images, generate_asu_images


def _instance(index, group, x, *, shift=(0, 0, 0), operation=0):
    return CrystalAtomInstance(index, operation, shift, np.asarray([x / 10, 0.2, 0.3]),
                               np.asarray([x, 2.0, 3.0]), "C", f"C{index}",
                               disorder_assembly="A", disorder_group=group)


@pytest.mark.parametrize("kind", ["same", "cell", "operation", "common"])
def test_covalent_disorder_exclusion_is_local_to_assembly_image(monkeypatch, kind):
    monkeypatch.setattr(connectivity, "infer_covalent_display_bonds_native", lambda *args, **kwargs: None)
    first = _instance(0, "1", 0)
    second = _instance(1, "0" if kind == "common" else "2", 1.5,
                       shift=(1, 0, 0) if kind == "cell" else (0, 0, 0),
                       operation=1 if kind == "operation" else 0)
    pairs = connectivity.infer_display_bonds([first, second])
    assert [(bond.i, bond.j) for bond in pairs] == ([] if kind == "same" else [(0, 1)])


def test_native_input_encodes_local_assembly_images(monkeypatch):
    first = _instance(0, "1", 0)
    second = _instance(1, "2", 1.5, shift=(1, 0, 0))
    third = _instance(2, "2", -1.5)

    def native_pairs(positions, radii, elements, assemblies, groups, excluded, **kwargs):
        assert assemblies[0] != assemblies[1]
        assert assemblies[0] == assemblies[2]
        return [(0, 1)]

    monkeypatch.setattr(connectivity, "infer_covalent_display_bonds_native", native_pairs)
    assert [(bond.i, bond.j) for bond in connectivity.infer_display_bonds([first, second, third])] == [(0, 1)]


def test_unwrapped_alternative_sites_keep_their_generating_assembly_image(monkeypatch):
    monkeypatch.setenv("MOLEVIA_DISABLE_NATIVE", "1")
    cell = UnitCell.from_parameters(10, 10, 10, 90, 90, 90)
    crystal = CrystalStructure("split", "", cell, [
        CrystalSite("C1A", "C", np.asarray([0.95, 0.2, 0.3]), disorder_assembly="A", disorder_group="1"),
        CrystalSite("C1B", "C", np.asarray([0.05, 0.2, 0.3]), disorder_assembly="A", disorder_group="2"),
    ], [SymmetryOperation(0, np.eye(3), np.zeros(3), "x,y,z")])
    instances, _ = flatten_images(generate_asu_images(crystal, ((0, 2), (0, 1), (0, 1))))
    first, second, translated_first, translated_second = instances
    assert first.cell_shift != second.cell_shift
    assert connectivity._same_disorder_exclusion(first, second)
    assert not connectivity._same_disorder_exclusion(first, translated_second)
    assert connectivity._same_disorder_exclusion(translated_first, translated_second)
    assert first.disorder_assembly_shift == second.disorder_assembly_shift == (0, 0, 0)
    assert translated_first.disorder_assembly_shift == translated_second.disorder_assembly_shift == (1, 0, 0)


def test_explicit_assembly_shift_is_translated_when_generating_environment(tmp_path):
    from molecule_editor.crystal.cif_reader import read_cif_crystal
    from molecule_editor.crystal.packing import build_display_molecule
    from molecule_editor.crystal.environment_service import build_environment_from_molecule

    path = tmp_path / "disorder.cif"
    path.write_text("""data_images
_cell_length_a 5
_cell_length_b 10
_cell_length_c 10
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_disorder_assembly
_atom_site_disorder_group
O1A O 0.2 0.3 0.4 A 1
O1B O 0.2 0.32 0.4 A 2
""", encoding="utf-8")
    mol = build_display_molecule(read_cif_crystal(str(path)), "asymmetric")
    result = build_environment_from_molecule(mol, [0], radius=5.1)
    generated = [instance for instance in result.instances if instance.site_index == 0]
    assert len(generated) >= 3
    for instance in generated:
        assert instance.disorder_assembly_shift == instance.cell_shift
