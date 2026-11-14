from pathlib import Path

from molecule_editor.core.xtb_results import is_xtb_output, read_xtb_results, read_xtb_results_all


def test_xtb_results_reader_extracts_energy_structure_and_charges(tmp_path: Path):
    log = tmp_path / "xtb.log"
    log.write_text("""
           x T B     GFN2-xTB
 | TOTAL ENERGY       -5.432100 Eh
 molecular dipole moment / Debye
          X          Y          Z
        0.1000     0.2000     0.3000
""", encoding="utf-8")
    (tmp_path / "xtbopt.xyz").write_text("2\nopt\nH 0 0 0\nH 0 0 0.74\n", encoding="utf-8")
    (tmp_path / "charges").write_text("0.1 -0.1\n", encoding="utf-8")

    assert is_xtb_output(log)
    result = read_xtb_results(log)
    assert result.program_id == "xtb"
    assert result.energies[-1].energy_hartree == -5.4321
    assert len(result.structures[-1].atoms) == 2
    assert [c.charge for c in result.charges] == [0.1, -0.1]
    assert result.dipole is not None
    mol = read_xtb_results_all(log)[-1]
    assert mol.metadata["program_id"] == "xtb"
    assert mol.metadata["calculation_result"]["energies"]


def test_xtb_output_detection_without_xtb_banner(tmp_path: Path) -> None:
    log = tmp_path / "xtb.log"
    log.write_text(
        """
          | TOTAL ENERGY       -5.000000 Eh
molecular dipole:
     x          y          z       total
   0.0000     0.0000     1.8500    1.8500
""",
        encoding="utf-8",
    )
    assert is_xtb_output(log)


def test_xtb_output_detection_accepts_spaced_banner_without_method_label(tmp_path: Path) -> None:
    log = tmp_path / "minimal-xtb.log"
    log.write_text("| x T B   minimal sample log |\nTOTAL ENERGY -5.070000 Eh\n", encoding="utf-8")

    assert is_xtb_output(log)


def test_xtb_results_reader_uses_single_sibling_xyz_when_xtbopt_missing(tmp_path: Path) -> None:
    log = tmp_path / "xtb.log"
    log.write_text(
        """
          | TOTAL ENERGY       -1.234500 Eh
molecular dipole:
     x          y          z       total
   0.0000     0.0000     0.1000    0.1000
""",
        encoding="utf-8",
    )
    # No xtbopt.xyz, no xtb.xyz. Only one sibling xyz is present.
    (tmp_path / "water.xyz").write_text("3\nwater\nO 0 0 0\nH 0 0 1\nH 1 0 0\n", encoding="utf-8")

    result = read_xtb_results(log)
    assert result.structures
    assert len(result.structures[-1].atoms) == 3
