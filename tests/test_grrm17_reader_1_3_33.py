from pathlib import Path

import pytest

from molecule_editor.core.molecule_io import read_gaussian_input, read_output_log_all
from molecule_editor.core.program_registry import get_program, source_format_to_program_id
from tests.fixtures.grrm.fixtures import write_min_log, write_repath_log


def test_grrm17_input_is_detected_without_treating_it_as_gaussian(tmp_path: Path) -> None:
    path = tmp_path / "afir.com"
    path.write_text("%infile=previous\n# SC-AFIR/xtb\n\n0 1\nC 0 0 0\nH 0 0 1\nOptions\nEND\n", encoding="utf-8")

    molecule = read_gaussian_input(str(path))

    assert molecule.source_format == "grrm17_input"
    assert len(molecule.atoms) == 2
    assert molecule.metadata["grrm17_input"]["infile"] == "previous"


def test_grrm17_structure_list_and_lup_node_log_are_read_as_records(tmp_path: Path) -> None:
    list_path = tmp_path / "job_EQ_list.log"
    list_path.write_text(
        "List of Equilibrium Structures\n# Geometry of EQ 0, SYMMETRY = C1\nC 0 0 0\nH 0 0 1\nEnergy = -10.5\n# Geometry of EQ 1, SYMMETRY = C1\nC 0 0 0.1\nH 0 0 1.1\nEnergy = -10.6\n",
        encoding="utf-8",
    )
    lup_path = tmp_path / "LUP0_LUPOUT0.log"
    lup_path.write_text("# NODE 0; Energy = -1.0\nH 0 0 0\n# NODE 1; Energy = -0.9\nH 0 0 0.1\n", encoding="utf-8")

    records = read_output_log_all(str(list_path))
    nodes = read_output_log_all(str(lup_path))

    assert [record.metadata["grrm17"]["record_kind"] for record in records] == ["EQ", "EQ"]
    assert records[-1].metadata["grrm17"]["energy_hartree"] == pytest.approx(-10.6)
    assert [node.metadata["grrm17"]["record_kind"] for node in nodes] == ["LUP node", "LUP node"]


def test_grrm17_log_without_coordinates_is_a_read_only_summary(tmp_path: Path) -> None:
    path = tmp_path / "LUP0_LUPOUTg.log"
    path.write_text("Update the reaction path by the locally updated planes method\n", encoding="utf-8")

    records = read_output_log_all(str(path))

    assert len(records) == 1
    assert not records[0].atoms
    assert records[0].read_only is True
    assert records[0].metadata["grrm17"]["record_kind"] == "summary"


def test_grrm17_registry_advertises_single_file_result_reader() -> None:
    capabilities = get_program("grrm17")
    assert capabilities is not None
    assert capabilities.can_read_results is True
    assert capabilities.supports_trajectory is True
    assert capabilities.result_reader_id == "grrm17_reader"
    assert source_format_to_program_id("grrm17_log") == "grrm17"


def test_grrm17_frames_with_different_element_order_always_keep_a_bond_list(tmp_path: Path) -> None:
    path = tmp_path / "reordered.log"
    path.write_text(
        "# NODE 0\nC 0 0 0\nH 0 0 1\n# NODE 1\nH 0 0 1\nC 0 0 0\n",
        encoding="utf-8",
    )

    records = read_output_log_all(str(path))

    assert len(records) == 2
    assert all(isinstance(record.bonds, list) for record in records)


def test_grrm17_approximate_geometry_closes_the_preceding_iteration(tmp_path: Path) -> None:
    records = read_output_log_all(str(write_min_log(tmp_path)))
    iteration_45 = next(record for record in records if record.metadata["grrm17"]["record_kind"] == "Iteration" and record.metadata["grrm17"]["record_index"] == 45)

    assert len(iteration_45.atoms) == 34
    assert iteration_45.metadata["bond_connectivity_inferred_per_structure"] is True
    assert [record.metadata["grrm17"]["label"] for record in records] == ["Iteration 45", "EQ 0"]
    assert len(records[-1].atoms) == 34


def test_grrm17_repath_records_skip_expensive_order_inference(tmp_path: Path) -> None:
    records = read_output_log_all(str(write_repath_log(tmp_path)))

    assert len(records) == 185
    assert [record.metadata["grrm17"]["record_index"] for record in records
            if record.metadata["grrm17"]["record_kind"] == "LUP node"] == list(range(182))
    assert all(isinstance(record.bonds, list) for record in records)
    assert all(record.metadata["skip_auto_bond_order_inference"] == "grrm17_per_structure_connectivity" for record in records)


def test_grrm17_non_coordinate_line_ends_a_coordinate_block(tmp_path: Path) -> None:
    records = read_output_log_all(str(write_repath_log(tmp_path)))
    eq_11 = next(record for record in records if record.metadata["grrm17"]["label"] == "EQ 11")
    iteration_25 = next(record for record in records if record.metadata["grrm17"]["label"] == "Iteration 25")

    assert len(eq_11.atoms) == 24
    assert len(iteration_25.atoms) == 24
    assert len(records[-1].atoms) == 24
    assert all(atom.z == 1.0 for atom in eq_11.atoms)
    assert all(atom.z == 4.0 for atom in iteration_25.atoms)
