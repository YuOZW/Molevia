from molecule_editor.core.models import Atom, Molecule
from molecule_editor.crystal.xrd import PowderXrdOptions, compute_powder_xrd_pattern, powder_xrd_pattern_csv


def test_powder_xrd_pattern_has_broadened_grid():
    mol = Molecule(
        "xrd",
        "",
        [Atom("C", 0, 0, 0)],
        metadata={
            "crystal_view": True,
            "crystal_unit_cell": {"frac_to_cart": [[5, 0, 0], [0, 5, 0], [0, 0, 5]]},
            "crystal_instances": [{"frac": [0, 0, 0]}],
        },
    )
    pattern = compute_powder_xrd_pattern(mol, PowderXrdOptions(two_theta_max=50.0, step=0.1, fwhm=0.2))
    assert pattern["peaks"]
    assert len(pattern["x"]) == len(pattern["y"])
    assert max(pattern["y"]) <= 100.000001
    assert "two_theta,intensity" in powder_xrd_pattern_csv(pattern)
