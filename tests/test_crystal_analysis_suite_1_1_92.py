from __future__ import annotations

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.crystal.analysis_suite import (
    MorphologyOptions,
    PolyhedraSelectionOptions,
    VoidAnalysisParameters,
    build_bfdh_morphology_faces,
    build_crystal_analysis_suite_summary,
    build_void_parameter_state,
    label_xrd_peaks,
    miller_plane_state_from_hkl,
    plan_polyhedra_targets,
    reference_pattern_overlay,
    xrd_wavelength_presets,
)
from molecule_editor.crystal.void_grid import VoidSurfaceOptions, estimate_void_fraction
from molecule_editor.crystal.xrd import PowderXrdOptions, compute_powder_xrd_pattern


def _crystal_molecule() -> Molecule:
    atoms = [
        Atom("Na", 0.0, 0.0, 0.0),
        Atom("Cl", 2.82, 0.0, 0.0),
        Atom("Cl", 0.0, 2.82, 0.0),
        Atom("Cl", 0.0, 0.0, 2.82),
        Atom("Cl", -2.82, 0.0, 0.0),
    ]
    bonds = [Bond(0, 1), Bond(0, 2), Bond(0, 3), Bond(0, 4)]
    mol = Molecule("test crystal", "", atoms, bonds, source_format="cif")
    mol.metadata.update(
        {
            "crystal_view": True,
            "crystal_unit_cell": {
                "frac_to_cart": [[5.64, 0.0, 0.0], [0.0, 5.64, 0.0], [0.0, 0.0, 5.64]],
            },
            "crystal_instances": [
                {"frac": [0.0, 0.0, 0.0], "symmetry_code": "x,y,z"},
                {"frac": [0.5, 0.0, 0.0], "symmetry_code": "x+1/2,y,z"},
                {"frac": [0.0, 0.5, 0.0], "symmetry_code": "x,y+1/2,z"},
                {"frac": [0.0, 0.0, 0.5], "symmetry_code": "x,y,z+1/2"},
                {"frac": [0.5, 0.0, 0.0], "symmetry_code": "x-1/2,y,z"},
            ],
        }
    )
    return mol


def test_xrd_pattern_peak_labels_and_reference_overlay() -> None:
    mol = _crystal_molecule()
    pattern = compute_powder_xrd_pattern(mol, PowderXrdOptions(wavelength=1.5406, two_theta_max=80.0, max_index=4))
    labels = label_xrd_peaks(pattern, min_intensity=1.0, max_labels=8)
    assert labels
    assert labels[0].label
    assert labels[0].two_theta <= 80.0

    overlay = reference_pattern_overlay(pattern, [{"two_theta": labels[0].two_theta + 0.01, "intensity": 50.0, "label": "ref"}], tolerance=0.05)
    assert overlay.reference_count == 1
    assert overlay.matched_count == 1
    assert overlay.rows[0]["matched"] is True

    presets = xrd_wavelength_presets()
    assert "Cu Kα" in presets
    assert abs(presets["Cu Kα"] - 1.5406) < 1.0e-3


def test_void_parameter_state_uses_probe_grid_threshold_and_style() -> None:
    mol = _crystal_molecule()
    opts = VoidAnalysisParameters(probe_radius=1.0, grid_resolution=14, threshold=0.2, surface_style="mesh").clipped()
    estimate = estimate_void_fraction(mol, VoidSurfaceOptions(probe_radius=opts.probe_radius, grid_resolution=opts.grid_resolution))
    state = build_void_parameter_state(estimate, opts)
    assert state["probe_radius"] == 1.0
    assert state["grid_resolution"] == 14
    assert state["threshold"] == 0.2
    assert state["surface_style"] == "mesh"
    assert "void_fraction_percent" in state


def test_miller_plane_hkl_state_validation() -> None:
    state = miller_plane_state_from_hkl("1 0 -1")
    assert state.hkl == (1, 0, -1)
    assert state.visible is True
    assert state.label == "(1 0 -1)"

    hidden = miller_plane_state_from_hkl((0, 0, 0))
    assert hidden.visible is False
    assert hidden.warning


def test_polyhedra_selector_targets_center_and_ligand_elements() -> None:
    mol = _crystal_molecule()
    options = PolyhedraSelectionOptions(center_elements=("Na",), ligand_elements=("Cl",), min_distance=1.0, max_distance=3.2)
    records = plan_polyhedra_targets(mol, options)
    assert records
    assert records[0].center_element == "Na"
    assert set(records[0].ligand_elements) == {"Cl"}
    assert len(records[0].ligand_indices) >= 4


def test_morphology_bfdh_faces_are_generated_from_hkl() -> None:
    mol = _crystal_molecule()
    faces = build_bfdh_morphology_faces(mol, MorphologyOptions(max_index=2, min_relative_area=0.0))
    assert faces
    assert all(face.hkl != (0, 0, 0) for face in faces)
    assert all(face.d_spacing > 0.0 for face in faces)


def test_crystal_analysis_suite_summary_contains_all_sections() -> None:
    mol = _crystal_molecule()
    summary = build_crystal_analysis_suite_summary(mol)
    assert "Powder XRD" in summary
    assert "Void" in summary
    assert "Miller" in summary
    assert "Polyhedra" in summary
    assert "Morphology" in summary
