from itertools import product

import numpy as np
import pytest

from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.parser_progress import ParserCancellationToken, ParserCancelledError
from molecule_editor.crystal.environment_service import CrystalEnvironmentRequest, build_environment_from_molecule, build_environment_result
from molecule_editor.crystal.models import CrystalSite, CrystalStructure, UnitCell
from molecule_editor.crystal.packing import build_display_molecule
from molecule_editor.crystal.symmetry import identity_operation


def _crystal(cell, sites):
    return CrystalStructure("metric", "", cell, sites, [identity_operation()])


def test_skew_cell_neighbors_match_independent_cartesian_translation_search():
    crystal = _crystal(UnitCell.from_parameters(10, 10, 20, 90, 90, 10), [CrystalSite("H1", "H", np.array([0.1, 0.1, 0.1]))])
    source = build_display_molecule(crystal, "packing_1x1x1")
    radius = 12.0
    result = build_environment_from_molecule(source, [0], radius=radius)
    expected = {
        shift for shift in product(range(-12, 13), repeat=3)
        if np.linalg.norm(crystal.cell.frac_to_cartesian(np.asarray(shift))) <= radius + 1e-10
    }
    actual = {tuple(instance.cell_shift) for instance in result.instances}
    assert (6, -6, 0) in expected
    assert actual == expected


def test_environment_keeps_complete_molecule_without_unrelated_asu_components():
    crystal = _crystal(UnitCell.from_parameters(20, 20, 20, 90, 90, 90), [
        CrystalSite("C1", "C", np.array([0.1, 0.1, 0.1])),
        CrystalSite("C2", "C", np.array([0.17, 0.1, 0.1])),
        CrystalSite("O1", "O", np.array([0.6, 0.6, 0.6])),
    ])
    source = build_display_molecule(crystal, "packing_1x1x1")
    result = build_environment_from_molecule(source, [0], radius=0)
    assert {instance.label for instance in result.instances} == {"C1", "C2"}
    assert np.isclose(np.linalg.norm(result.instances[0].cart - result.instances[1].cart), 1.4)


def test_environment_cancellation_is_observed_before_expansion():
    crystal = _crystal(UnitCell.from_parameters(10, 10, 10, 90, 90, 90), [CrystalSite("H1", "H", np.array([0.1, 0.1, 0.1]))])
    token = ParserCancellationToken()
    token.cancel()
    request = CrystalEnvironmentRequest(crystal, [{"site_index": 0, "symop_index": 0, "cell_shift": (0, 0, 0), "cart": [1, 1, 1]}], options=DocumentLoadOptions(parser_cancel_token=token))
    with pytest.raises(ParserCancelledError):
        build_environment_result(request)
