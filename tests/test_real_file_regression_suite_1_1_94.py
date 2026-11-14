from __future__ import annotations

from pathlib import Path

from molecule_editor.core.real_file_regression import (
    available_regression_fixtures,
    check_expected_smoke_result,
    fixture_roadmap_coverage,
    load_fixture_manifest,
    loadable_regression_fixtures,
    release_fixture_size_violations,
    smoke_load_regression_fixture,
)
from molecule_editor.core.molecule_io import read_structure_file
from molecule_editor.core.psi4_output import read_psi4_output_all
from molecule_editor.workflow import WorkflowState, workflow_state_for_molecule

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "tests" / "fixtures" / "manifest.json"


def test_1_1_94_manifest_covers_real_file_regression_classes() -> None:
    entries = available_regression_fixtures(MANIFEST)
    coverage = fixture_roadmap_coverage(entries)

    required = {
        "gaussian_normal_termination_log",
        "gaussian_abnormal_termination_log",
        "gaussian_frequency_log",
        "fchk_orbital_density",
        "cube_density",
        "disorder_cif",
        "polymeric_mof_cif",
        "multi_xyz_trajectory",
        "multi_sdf_records",
        "metal_complex",
        "orca_result",
        "psi4_result",
        "qchem_result",
        "cp2k_result",
        "molden_result",
    }
    assert required.issubset(set(coverage)), sorted(required - set(coverage))

    data = load_fixture_manifest(MANIFEST)
    planned_ids = {entry["id"] for entry in data["planned_fixtures"]}
    assert "external_gaussian_50_log_corpus" in planned_ids
    assert "external_cif_50_corpus" in planned_ids
    assert "external_fchk_cube_20_corpus" in planned_ids


def test_1_1_94_all_loadable_available_fixtures_smoke_load_and_match_policy() -> None:
    failures: list[str] = []
    for entry in loadable_regression_fixtures(MANIFEST):
        result = smoke_load_regression_fixture(ROOT, entry)
        for failure in check_expected_smoke_result(entry, result):
            failures.append(f"{entry.id}: {failure}")
    assert failures == []


def test_1_1_94_gaussian_abnormal_log_is_readable_with_error_diagnostics() -> None:
    entry = {item.id: item for item in available_regression_fixtures(MANIFEST)}["gaussian_abnormal_scf_failure"]
    result = smoke_load_regression_fixture(ROOT, entry)

    assert result.document_kinds == ("calculation",)
    assert result.read_only_values == (True,)
    assert "gaussian.error_termination" in result.diagnostic_codes
    assert "gaussian.scf_not_converged" in result.diagnostic_codes


def test_1_1_94_cif_diagnostics_fixtures_expose_expected_codes() -> None:
    entries = {item.id: item for item in available_regression_fixtures(MANIFEST)}
    disorder = smoke_load_regression_fixture(ROOT, entries["cif_disorder_adp"])
    polymeric = smoke_load_regression_fixture(ROOT, entries["cif_polymeric_metal"])

    assert "cif.disorder.summary" in disorder.diagnostic_codes
    assert "cif.occupancy.summary" in disorder.diagnostic_codes
    assert "cif.adp.invalid" in disorder.diagnostic_codes
    assert "cif.polymeric_network" in polymeric.diagnostic_codes
    assert "cif.metal_coordination" in polymeric.diagnostic_codes


def test_1_1_94_multi_xyz_and_sdf_are_trajectory_viewer_read_only() -> None:
    for rel in ["tests/fixtures/structures/water_trajectory.xyz", "tests/fixtures/structures/water_multi.sdf"]:
        mols = read_structure_file(str(ROOT / rel))
        assert len(mols) == 2
        assert all(mol.read_only for mol in mols)
        assert {workflow_state_for_molecule(mol) for mol in mols} == {WorkflowState.TRAJECTORY_VIEWER}
        assert all(mol.metadata.get("multi_structure_document") for mol in mols)


def test_1_1_94_volumetric_fixtures_are_read_only_result_documents() -> None:
    fchk = read_structure_file(str(ROOT / "tests/fixtures/fchk/water_minimal.fchk"))[0]
    cube = read_structure_file(str(ROOT / "tests/fixtures/cube/water_density.cube"))[0]

    assert fchk.read_only is True
    assert cube.read_only is True
    assert fchk.metadata["fchk"]["n_basis"] == 7
    assert len(fchk.metadata["orbital_analysis"]["orbitals"]) == 7
    assert cube.cube is not None
    assert cube.cube.grid is not None
    assert cube.cube.grid.values.size == 8


def test_1_1_94_multi_program_examples_include_psi4_and_new_foundation_readers() -> None:
    psi4 = read_psi4_output_all(ROOT / "tests/fixtures/psi4/water_output.dat")[0]
    orca = read_structure_file(str(ROOT / "tests/fixtures/orca/water_orca.out"))[0]
    qchem = read_structure_file(str(ROOT / "tests/fixtures/qchem/water_qchem.out"))[0]
    cp2k = read_structure_file(str(ROOT / "tests/fixtures/cp2k/water_cp2k.out"))[0]
    molden = read_structure_file(str(ROOT / "tests/fixtures/molden/water_minimal.molden"))[0]

    assert psi4.metadata["program_id"] == "psi4"
    assert orca.metadata["program_id"] == "orca"
    assert qchem.metadata["program_id"] == "qchem"
    assert cp2k.metadata["program_id"] == "cp2k"
    assert molden.source_format == "molden"
    assert all(mol.read_only for mol in [psi4, orca, qchem, cp2k, molden])


def test_1_1_94_release_fixture_policy_keeps_default_suite_small() -> None:
    assert release_fixture_size_violations(ROOT, MANIFEST) == ()
    data = load_fixture_manifest(MANIFEST)
    assert "test_calculation_logs" in data["policy"]["large_fixture_strategy"]
    assert int(data["policy"]["release_size_limit_bytes_per_fixture"]) <= 200_000
