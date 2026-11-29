import numpy as np
import pytest

from molecule_editor.crystal.adp import b_to_u, probability_scale, tensor_from_components, validate_uij


def test_adp_b_to_u_and_tensor_validation():
    assert b_to_u(8.0 * np.pi * np.pi) == 1.0
    tensor = tensor_from_components([0.01, 0.02, 0.03, 0.0, 0.0, 0.0])
    result = validate_uij("C1", tensor)
    assert result.is_positive_definite
    assert result.eigenvalues == (0.01, 0.02, 0.03)

    bad = tensor_from_components([0.01, -0.02, 0.03, 0.0, 0.0, 0.0])
    assert not validate_uij("C2", bad).is_positive_definite


def test_probability_scale_known_values():
    assert probability_scale(0.50) > 1.5
    assert probability_scale(0.95) > probability_scale(0.50)


@pytest.mark.parametrize("probability", [0.10, 0.30, 0.43, 0.50, 0.70, 0.90, 0.99])
def test_probability_scale_matches_three_dimensional_gaussian(probability):
    from scipy.stats import chi2

    assert probability_scale(probability) == pytest.approx(np.sqrt(chi2.ppf(probability, 3)), rel=1.0e-12)


def test_oblique_cif_adp_recovers_known_cartesian_sphere():
    from molecule_editor.crystal.adp import cif_u_to_cartesian, ellipsoid_transform
    from molecule_editor.crystal.models import UnitCell

    rows = UnitCell.from_parameters(7, 9, 12, 78, 103, 62).frac_to_cart
    lattice = rows.T
    basis = lattice @ np.diag(np.linalg.norm(np.linalg.inv(lattice), axis=1))
    expected = np.eye(3) * 0.0001
    inverse_basis = np.linalg.inv(basis)
    cif = inverse_basis @ expected @ inverse_basis.T
    cartesian = cif_u_to_cartesian(cif, rows)
    assert np.allclose(cartesian, expected, atol=1.0e-16)
    transform = ellipsoid_transform(cartesian, 0.43)
    assert np.linalg.det(transform) > 0.0
    assert np.allclose(transform @ transform.T, expected * probability_scale(0.43) ** 2)


def test_symmetric_image_adp_rotates_axes_and_preserves_eigenvalues():
    from molecule_editor.crystal.adp import transform_cartesian_adp
    from molecule_editor.crystal.models import UnitCell

    rows = UnitCell.from_parameters(7, 7, 12, 90, 90, 120).frac_to_cart
    rotation = np.array([[0, -1, 0], [1, -1, 0], [0, 0, 1]])
    tensor = np.diag([0.01, 0.04, 0.09])
    generated = transform_cartesian_adp(tensor, rows, rotation)
    assert np.allclose(np.linalg.eigvalsh(generated), np.linalg.eigvalsh(tensor))
    assert not np.allclose(generated, tensor)


def test_render_adp_distinguishes_invalid_missing_and_isotropic():
    from types import SimpleNamespace
    from molecule_editor.rendering.crystal_overlay_actors import _thermal_atom_transform

    molecule = SimpleNamespace(metadata={})
    atom = SimpleNamespace(radius=0.25)
    for record, expected in [({}, "missing"), ({"uiso": 0.02}, "isotropic"), ({"uiso": 0.0}, "invalid"), ({"uij": np.diag([0.02, -0.01, 0.03])}, "invalid")]:
        matrix, status = _thermal_atom_transform(molecule, atom, record, 43)
        assert status == expected
        assert np.isfinite(matrix).all()
    matrix, status = _thermal_atom_transform(molecule, atom, {"uij": np.diag([0.0001, 0.4, 1.0])}, 43)
    assert status == "anisotropic"
    assert np.allclose(np.linalg.svd(matrix, compute_uv=False), np.sqrt([1.0, 0.4, 0.0001]) * probability_scale(0.43))
