"""Compare R27 to independent OCC surfaces and a brute-force reference report."""

import json
from pathlib import Path

import numpy as np
import pytest
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkIOXML import vtkXMLPolyDataReader

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.crystal.cif_reader import read_cif_crystal
from molecule_editor.crystal.external_field import read_external_field
from molecule_editor.crystal.hirshfeld import analyze_hirshfeld


FIXTURES = Path(__file__).parent / "fixtures/crystal_r27"


def reference_molecule():
    path = FIXTURES / "acetic_acid.cif"
    crystal = read_cif_crystal(str(path))
    return Molecule("acetic acid", str(path), [
        Atom(site.element, *crystal.cell.frac_to_cartesian(site.frac)) for site in crystal.sites_asym
    ], metadata={"crystal_structure": crystal, "crystal_instances": [
        {"site_index": index, "symop_index": 0, "cell_shift": [0, 0, 0]} for index in range(len(crystal.sites_asym))
    ]})


@pytest.mark.parametrize("separation", [.3, .15])
def test_occ_surface_distances_and_area_decomposition(separation):
    molecule = reference_molecule()
    path = FIXTURES / f"acetic_{separation}.vtp"
    layer = read_external_field(path, molecule)
    analyzed = analyze_hirshfeld(layer, molecule, list(range(len(molecule.atoms))))
    analysis = analyzed["hirshfeld"]
    assert analysis["status"] == "verified", analysis["diagnostics"]
    reference = json.loads((FIXTURES / "reference.json").read_text(encoding="utf-8"))["resolutions"][str(separation)]
    reader = vtkXMLPolyDataReader()
    reader.SetFileName(str(path))
    reader.Update()
    data = reader.GetOutput()
    properties = analysis["point_properties"]
    np.testing.assert_allclose(np.asarray(analyzed["surface"]["points"])[reference["sample_indices"]],
                               reference["sample_external_xyz"], atol=1e-6, rtol=0)
    # OCC's ASCII PLY output uses six significant digits. 2e-5 Å covers its
    # coordinate and scalar rounding, independently measured in reference.json.
    for key in ("di", "de"):
        values = vtk_to_numpy(data.GetPointData().GetArray("OCC_" + key))
        np.testing.assert_allclose(properties[key], values, atol=2e-5, rtol=0)
        np.testing.assert_allclose(np.asarray(properties[key])[reference["sample_indices"]], reference["sample_" + key], atol=1e-10)
    np.testing.assert_allclose(np.asarray(properties["d_norm"])[reference["sample_indices"]], reference["sample_d_norm"], atol=1e-10)
    fingerprint = analysis["fingerprint"]
    assert fingerprint["total_area"] == pytest.approx(reference["area"], abs=1e-9)
    actual = {f"{pair['inside']}/{pair['outside']}": pair["percent"] for pair in fingerprint["pairs"]}
    assert actual == pytest.approx(reference["pair_percent"], abs=1e-9)
    assert fingerprint["unclassified_area"] == 0
    assert np.asarray(fingerprint["area"]).sum() == pytest.approx(fingerprint["total_area"], abs=1e-9)


def test_external_mesh_resolution_comparison_is_recorded():
    report = json.loads((FIXTURES / "reference.json").read_text(encoding="utf-8"))["resolutions"]
    coarse, fine = report["0.3"], report["0.15"]
    assert fine["triangles"] > 3 * coarse["triangles"]
    assert abs(fine["area"] - coarse["area"]) / fine["area"] < .01
    for pair in coarse["pair_percent"]:
        assert abs(coarse["pair_percent"][pair] - fine["pair_percent"][pair]) < 1.0


def test_d_norm_range_is_applied_preserved_and_zero_stays_neutral(tmp_path):
    from molecule_editor.crystal.external_field_display import field_color, field_legend, field_range, shared_field_ranges
    from molecule_editor.crystal.scene_storage import capture_crystal_scene, decode_crystal_scene
    from molecule_editor.gui.crystal_external_field_jobs import _compute

    molecule = reference_molecule()
    original = read_external_field(FIXTURES / "acetic_0.3.vtp", molecule)
    layer = analyze_hirshfeld(original, molecule, list(range(len(molecule.atoms))))
    updated = _compute(molecule, "regenerate", {
        "layer": layer, "settings": {"scalar_range": [.1, .8], "color_mode": "solid"},
    }, None)
    assert updated["display"]["scalar_range"] == layer["display"]["scalar_range"]
    assert updated["display"]["color_mode"] == layer["display"]["color_mode"]
    assert field_range(updated) == [.1, .8]
    red, _, blue, _ = field_color(.2, field_legend(updated, {}))
    assert blue > red
    molecule.metadata["crystal_external_fields"] = [updated]
    restored = decode_crystal_scene(capture_crystal_scene(molecule), tmp_path / "scene.molevia-scene")
    assert field_range(restored.metadata["crystal_external_fields"][0]) == [.1, .8]
    layer["hirshfeld"]["display_range"] = [-.6, .6]
    molecule.metadata["crystal_external_fields"] = [layer]
    ranges = shared_field_ranges([molecule, restored])
    assert list(ranges.values()) == [(-.6, .8)]
    restored_layer = restored.metadata["crystal_external_fields"][0]
    assert field_color(.2, field_legend(layer, ranges)) == field_color(.2, field_legend(restored_layer, ranges))
    restored_layer["hirshfeld"]["manifest"]["vdw_radii"]["values"]["H"] = 1.15
    assert shared_field_ranges([molecule, restored]) == {}
