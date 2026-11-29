from copy import deepcopy
import json

import numpy as np
import pytest

from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.parser_progress import ParserCancellationToken, ParserCancelledError
from molecule_editor.crystal.energy_framework import (
    build_energy_framework, energy_framework_issues, energy_pair_display, read_energy_framework,
    validate_energy_framework,
)
from molecule_editor.crystal.external_field import field_structure_identity
from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell


def fixture():
    cell = UnitCell.from_parameters(5, 6, 7, 75, 80, 85)
    crystal = CrystalStructure("energy", "", cell, [CrystalSite("C1", "C", np.array([.2, .3, .4]))],
                               [SymmetryOperation(1, np.eye(3), np.zeros(3), "x,y,z"),
                                SymmetryOperation(2, -np.eye(3), np.zeros(3), "-x,-y,-z")],
                               metadata={"cif_source_sha256": "a" * 64, "data_block": "energy"})
    molecule = Molecule("energy", "", [Atom("C", *cell.frac_to_cartesian(crystal.sites_asym[0].frac))],
                         metadata={"crystal_structure": crystal})

    def endpoint(shift, op=0):
        return [json.dumps(["a" * 64, "energy", 0, op, shift])]

    payload = {"format": "molevia-energy-framework", "schema_version": 1, "name": "synthetic",
               "target": field_structure_identity(molecule), "model": "synthetic numeric fixture",
               "software": "unit test", "software_version": "1", "provenance": {"source": "analytic"},
               "energy_unit": "kcal/mol", "sign_convention": "negative_attractive", "components": ["total"],
               "pairs": [{"id": "p1", "first": endpoint([0, 0, 0]), "second": endpoint([2, 0, 0]),
                          "energies": {"total": -2}}]}
    return molecule, payload, endpoint


def test_energy_registration_unit_conversion_and_linear_radius_are_exact():
    molecule, payload, _ = fixture()
    record = build_energy_framework(payload, molecule)
    pair, = record["pairs"]
    assert pair["status"] == "resolved"
    assert pair["energies"]["total"] == pytest.approx(-8.368)
    cell = molecule.metadata["crystal_structure"].cell
    np.testing.assert_allclose(np.asarray(pair["second"]["centroid"]) - pair["first"]["centroid"], cell.frac_to_cart[0] * 2)
    appearance = energy_pair_display(pair, record)
    assert appearance["state"] == "visible"
    assert appearance["radius"] == pytest.approx(.16736)
    assert appearance["color"][2] > appearance["color"][0]
    assert validate_energy_framework(record, molecule) == record


def test_reverse_translated_and_symmetry_equivalent_pairs_are_deduplicated():
    molecule, payload, endpoint = fixture()
    payload["pairs"].extend([
        {"id": "reversed", "first": endpoint([2, 0, 0]), "second": endpoint([0, 0, 0]), "energies": {"total": -2}},
        {"id": "translated", "first": endpoint([4, 1, 0]), "second": endpoint([6, 1, 0]), "energies": {"total": -2}},
        {"id": "inversion", "first": endpoint([0, 0, 0], 1), "second": endpoint([-2, 0, 0], 1), "energies": {"total": -2}},
    ])
    record = build_energy_framework(payload, molecule)
    assert [pair["status"] for pair in record["pairs"]] == ["resolved", "duplicate", "duplicate", "duplicate"]
    assert {pair["duplicate_of"] for pair in record["pairs"][1:]} == {"p1"}
    payload["pairs"][-1]["energies"]["total"] = -3
    conflict = build_energy_framework(payload, molecule)
    assert conflict["pairs"][0]["status"] == conflict["pairs"][-1]["status"] == "conflict"


def test_zero_missing_positive_and_threshold_boundary_remain_distinct():
    molecule, payload, endpoint = fixture()
    payload["energy_unit"] = "kJ/mol"
    payload["pairs"] = [{"id": str(index), "first": endpoint([0, 0, 0]), "second": endpoint([index + 1, 0, 0]),
                         "energies": {"total": value}} for index, value in enumerate((None, 0, 1, -2))]
    record = build_energy_framework(payload, molecule, settings={"threshold": 2})
    assert [energy_pair_display(pair, record)["state"] for pair in record["pairs"]] == ["missing", "zero", "below_threshold", "visible"]
    payload["sign_convention"] = "positive_attractive"
    inverted = build_energy_framework(payload, molecule)
    assert inverted["pairs"][-1]["energies"]["total"] == 2
    assert energy_pair_display(inverted["pairs"][-1], inverted)["color"][0] > .8


def test_unknown_images_and_changed_target_are_retained_as_diagnostics():
    molecule, payload, endpoint = fixture()
    payload["pairs"][0]["second"] = [json.dumps(["a" * 64, "energy", 99, 0, [0, 0, 0]])]
    record = build_energy_framework(payload, molecule)
    assert record["pairs"][0]["status"] == "unresolved"
    assert record["issues"][0]["pair_id"] == "p1"
    payload["target"]["structure_sha256"] = "b" * 64
    record = build_energy_framework(payload, molecule)
    assert record["pairs"][0]["status"] == "unresolved"
    assert any(row["code"] == "energy_target_mismatch" for row in record["issues"])


def test_equivalent_special_position_images_cannot_belong_to_both_endpoints():
    molecule, payload, _ = fixture()
    crystal = molecule.metadata["crystal_structure"]
    crystal.sites_asym[0].frac = np.zeros(3)
    crystal.sites_asym.append(CrystalSite("C2", "C", np.array([.1, 0, 0])))
    payload["target"] = field_structure_identity(molecule)

    def atom(site, operation, shift):
        return json.dumps(["a" * 64, "energy", site, operation, shift])

    payload["pairs"][0].update(
        first=[atom(0, 0, [0, 0, 0]), atom(1, 0, [0, 0, 0])],
        second=[atom(0, 1, [0, 0, 0]), atom(1, 0, [1, 0, 0])],
    )
    result = build_energy_framework(payload, molecule)
    assert result["pairs"][0]["status"] == "unresolved"
    assert "share an atom" in result["pairs"][0]["diagnostics"][0]

    # A translated special-position nucleus is a distinct periodic image.
    payload["pairs"][0]["second"][0] = atom(0, 1, [1, 0, 0])
    result = build_energy_framework(payload, molecule)
    assert result["pairs"][0]["status"] == "resolved"


def test_source_change_missing_and_saved_tampering_are_detected(tmp_path):
    molecule, payload, _ = fixture()
    path = tmp_path / "external.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    record = read_energy_framework(path, molecule)
    assert energy_framework_issues(record, molecule) == []
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    assert energy_framework_issues(record, molecule)[0]["code"] == "energy_source_changed"
    path.unlink()
    assert energy_framework_issues(record, molecule)[0]["code"] == "energy_source_unavailable"
    broken = deepcopy(record)
    broken["pairs"][0]["energies"]["total"] = 10
    with pytest.raises(ValueError, match="source unit"):
        validate_energy_framework(broken)
    token = ParserCancellationToken()
    token.cancel()
    with pytest.raises(ParserCancelledError):
        build_energy_framework(payload, molecule, options=DocumentLoadOptions(parser_cancel_token=token))
def test_vtk_cylinders_use_absolute_radius_in_world_coordinates():
    import numpy as np
    from vtkmodules.util.numpy_support import vtk_to_numpy

    from molecule_editor.gui.crystal_analysis_view import cylinder_actor

    actor = cylinder_actor([([0, 0, 0], [0, 0, 2], .125), ([3, 0, 0], [3, 0, 2], .75)],
                           (.2, .4, .8), .8)
    mapper = actor.GetMapper()
    mapper.Update()
    points = vtk_to_numpy(mapper.GetInput().GetPoints().GetData())
    for x, radius in ((0, .125), (3, .75)):
        subset = points[np.abs(points[:, 0] - x) < 1]
        assert len(subset) > 10
        distances = np.linalg.norm(subset[:, :2] - [x, 0], axis=1)
        np.testing.assert_allclose(distances, radius, atol=1e-7, rtol=0)

