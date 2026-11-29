from __future__ import annotations

from copy import deepcopy
import json

import numpy as np
import pytest

from molecule_editor.config.constants import BOHR_TO_ANGSTROM
from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.parser_progress import ParserCancellationToken, ParserCancelledError
from molecule_editor.crystal.external_field import (
    FIELD_METADATA_NAME, canonical_scalar_unit, external_field_issues, field_structure_identity,
    read_external_field, rebuild_external_field, validate_external_field,
)
from molecule_editor.crystal.external_field_display import shared_field_ranges
from molecule_editor.crystal.models import CrystalStructure, UnitCell


def _molecule():
    cell = UnitCell.from_parameters(5, 6, 7, 75, 80, 95)
    crystal = CrystalStructure("test", "", cell, [], [], metadata={"cif_source_sha256": "a" * 64, "data_block": "source"})
    return Molecule("test", "", [Atom("C", 0, 0, 0)], metadata={"crystal_structure": crystal})


def _cube(path, axes=None, *, sign=-1, origin=(0, 0, 0)):
    axes = axes if axes is not None else np.eye(3)
    header = ["synthetic", "scalar values are user-defined", "0 " + " ".join(map(str, origin))]
    header += [f"{sign * 2} " + " ".join(map(str, row)) for row in axes]
    path.write_text("\n".join(header) + "\n0 0 0 0 1 1 1 1\n", encoding="utf-8")
    return path


def test_cube_oblique_grid_axis_order_and_isosurface_are_exact(tmp_path):
    molecule = _molecule()
    axes = np.array([[.5, .1, .2], [0, .7, .1], [.1, .1, .9]])
    original = [atom.pos() for atom in molecule.atoms]
    path = _cube(tmp_path / "oblique.cube", axes, origin=(.2, .3, .4))
    field = read_external_field(path, molecule, {"quantity": "electron_density", "scalar_unit": "e/angstrom^3", "isovalue": .25})
    assert field["grid"]["dimensions"] == [2, 2, 2]
    np.testing.assert_allclose(field["grid"]["axes"], axes)
    mesh = np.asarray(field["surface"]["points"])
    fractional = (mesh - [.2, .3, .4]) @ np.linalg.inv(axes)
    np.testing.assert_allclose(fractional[:, 0], .25, atol=1e-7)
    assert set(np.round(fractional[:, 1], 7)) == {0, 1}
    assert len(field["surface"]["triangles"]) == 2
    assert "external_origin_offset" in {issue["code"] for issue in field["issues"]}
    assert [atom.pos() for atom in molecule.atoms] == original
    assert validate_external_field(field) == field


def test_fractional_coordinates_and_affine_correction_preserve_provenance(tmp_path):
    molecule = _molecule()
    path = _cube(tmp_path / "fractional.cube")
    cell = molecule.metadata["crystal_structure"].cell.frac_to_cart
    identity = field_structure_identity(molecule)
    field = read_external_field(path, molecule, {"coordinate_system": "fractional", "isovalue": .5,
                                              "target_hash": identity["source_sha256"]})
    np.testing.assert_allclose(field["grid"]["axes"], cell)
    permutation = [[0, 1, 0], [1, 0, 0], [0, 0, 1]]
    changed = rebuild_external_field(field, molecule, {"matrix": permutation, "translation": [1, 2, 3], "reason": "known axis permutation"})
    np.testing.assert_allclose(changed["grid"]["axes"], cell @ permutation)
    np.testing.assert_allclose(changed["grid"]["origin"], [1, 2, 3])
    assert changed["source_data"] == field["source_data"]
    assert changed["transform"]["reason"] == "known axis permutation"
    with pytest.raises(ValueError, match="根拠"):
        rebuild_external_field(field, molecule, {"translation": [1, 0, 0]})


def test_bohr_and_density_unit_conversion_uses_independent_factors(tmp_path):
    field = read_external_field(_cube(tmp_path / "bohr.cube", sign=1), _molecule(),
                                {"quantity": "electron_density", "scalar_unit": "e/bohr^3", "isovalue": 1.0})
    np.testing.assert_allclose(field["grid"]["axes"], np.eye(3) * BOHR_TO_ANGSTROM)
    assert field["grid"]["values"][-1] == pytest.approx(1 / BOHR_TO_ANGSTROM ** 3)
    assert field["scalar_unit"] == "e/angstrom^3"
    assert canonical_scalar_unit("electrostatic_potential", "hartree/e") == ("V", 27.211386245988)
    assert canonical_scalar_unit("unknown", "unknown") == ("unknown", 1.0)


def test_reset_manual_isovalue_and_scalar_range_to_data(tmp_path):
    molecule = _molecule()
    layer = read_external_field(_cube(tmp_path / "fixed.cube"), molecule,
                                {"isovalue": .8, "scalar_range": [.2, .9]})
    assert layer["display"]["scalar_range"] == [.2, .9]
    reset = rebuild_external_field(layer, molecule, {"isovalue": None, "scalar_range": None})
    assert reset["display"]["isovalue"] == .5
    assert reset["display"]["scalar_range"] == [0, 1]
    with pytest.raises(ValueError, match="JSON"):
        rebuild_external_field(layer, molecule, {"provenance": ["invalid"]})


def test_shared_field_range_groups_canonical_units_and_quantity(tmp_path):
    first, second = _molecule(), _molecule()
    source = _cube(tmp_path / "density.cube")
    first_layer = read_external_field(source, first, {
        "quantity": "electron_density", "scalar_unit": "e/angstrom^3", "scalar_range": [0, 1],
    })
    second_layer = read_external_field(source, second, {
        "quantity": "electron_density", "scalar_unit": "e/bohr^3", "scalar_range": [0, 7],
    })
    first.metadata["crystal_external_fields"] = [first_layer]
    second.metadata["crystal_external_fields"] = [second_layer]
    assert shared_field_ranges([first, second]) == {"electron_density [e/angstrom^3]": (0, 7)}
    second_layer["quantity"] = "difference_fourier"
    assert shared_field_ranges([first, second]) == {}
    second_layer["quantity"] = "electron_density"
    second_layer["scalar_unit"] = "unknown"
    assert shared_field_ranges([first, second]) == {}


def _vtp(path, *, metadata=None):
    from vtkmodules.vtkCommonCore import vtkDoubleArray, vtkPoints, vtkStringArray
    from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
    from vtkmodules.vtkIOXML import vtkXMLPolyDataWriter

    points = vtkPoints()
    for point in ((0, 0, 0), (1, 0, 0), (0, 1, 0)):
        points.InsertNextPoint(point)
    triangles = vtkCellArray()
    triangles.InsertNextCell(3)
    for index in range(3):
        triangles.InsertCellPoint(index)
    data = vtkPolyData()
    data.SetPoints(points)
    data.SetPolys(triangles)
    values = vtkDoubleArray()
    values.SetName("potential")
    for value in (-1, 0, 1):
        values.InsertNextValue(value)
    data.GetPointData().SetScalars(values)
    if metadata is not None:
        text = vtkStringArray()
        text.SetName(FIELD_METADATA_NAME)
        text.InsertNextValue(json.dumps(metadata))
        data.GetFieldData().AddArray(text)
    writer = vtkXMLPolyDataWriter()
    writer.SetFileName(str(path))
    writer.SetInputData(data)
    assert writer.Write()
    return path


def test_vtp_unknown_metadata_and_explicit_reconstruction(tmp_path):
    path = _vtp(tmp_path / "surface.vtp")
    molecule = _molecule()
    unknown = read_external_field(path, molecule)
    assert unknown["surface"]["points"] == []
    assert unknown["display"]["isovalue"] is None
    assert {"external_coordinates_unknown", "external_isovalue_unknown"} <= {row["code"] for row in unknown["issues"]}
    known = rebuild_external_field(unknown, molecule, {"coordinate_system": "cartesian", "coordinate_unit": "bohr",
                                                    "quantity": "electrostatic_potential", "scalar_unit": "hartree/e"})
    np.testing.assert_allclose(known["surface"]["points"][1], [BOHR_TO_ANGSTROM, 0, 0])
    np.testing.assert_allclose(known["surface"]["scalars"], [-27.211386245988, 0, 27.211386245988])
    assert known["display"]["isovalue"] is None


def test_source_hash_target_and_cell_diagnostics_are_explicit(tmp_path):
    molecule = _molecule()
    path = _vtp(tmp_path / "metadata.vtp", metadata={
        "quantity": "difference_fourier", "scalar_unit": "e/angstrom^3", "coordinate_unit": "angstrom", "coordinate_system": "cartesian",
        "isovalue": .3, "provenance": {"scattering_type": "X-ray", "method": "synthetic difference map"},
        "target": {"source_sha256": "b" * 64}, "cell": np.eye(3).tolist(),
    })
    field = read_external_field(path, molecule, {"provenance": {"method": "annotated map"}})
    assert field["display"]["isovalue"] == .3
    assert field["provenance"]["scattering_type"] == "X-ray"
    assert field["provenance"]["method"] == "annotated map"
    assert field["source_details"]["declared_metadata"]["provenance"]["method"] == "synthetic difference map"
    codes = {row["code"] for row in external_field_issues(field, molecule)}
    assert {"external_target_mismatch", "external_cell_mismatch"} <= codes
    path.write_bytes(path.read_bytes() + b"\n")
    assert "external_source_changed" in {row["code"] for row in external_field_issues(field, molecule)}
    path.unlink()
    assert "external_source_unavailable" in {row["code"] for row in external_field_issues(field, molecule)}
    assert "external_source_unavailable" not in {row["code"] for row in field["issues"]}


def test_cancellation_and_nonfinite_or_invalid_indices_are_rejected(tmp_path):
    path = _cube(tmp_path / "cancel.cube")
    token = ParserCancellationToken()
    token.cancel()
    with pytest.raises(ParserCancelledError):
        read_external_field(path, _molecule(), options=DocumentLoadOptions(parser_cancel_token=token))
    field = read_external_field(path, _molecule())
    broken = deepcopy(field)
    broken["surface"]["triangles"][0][0] = 10000
    with pytest.raises(ValueError, match="indices"):
        validate_external_field(broken)
    broken = deepcopy(field)
    broken["grid"]["values"][0] = float("nan")
    with pytest.raises(ValueError, match="scalar values"):
        validate_external_field(broken)
