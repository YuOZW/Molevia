from molecule_editor.core.models import Atom, Molecule
from molecule_editor.crystal.void_grid import VoidSurfaceOptions, estimate_void_fraction


def test_estimate_void_fraction_from_crystal_metadata():
    mol = Molecule(
        "cell",
        "",
        [Atom("C", 0, 0, 0)],
        metadata={
            "crystal_unit_cell": {"frac_to_cart": [[10, 0, 0], [0, 10, 0], [0, 0, 10]]},
            "crystal_instances": [{"frac": [0.5, 0.5, 0.5]}],
        },
    )
    result = estimate_void_fraction(mol, VoidSurfaceOptions(probe_radius=1.0, grid_resolution=12))
    assert result["available"] is True
    assert 0.0 < result["void_fraction"] < 1.0
    assert result["total_voxels"] == 12 ** 3
