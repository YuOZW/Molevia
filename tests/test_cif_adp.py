import numpy as np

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
