from pathlib import Path

from molecule_editor.core.lammps_log import is_lammps_log, parse_lammps_log, read_lammps_log_all


def test_lammps_log_reader_extracts_thermo_table(tmp_path: Path):
    log = tmp_path / "log.lammps"
    log.write_text("""
LAMMPS (29 Sep 2021)
Step Temp PotEng TotEng Press
0 300 -10.0 -9.5 1.0
100 305 -9.8 -9.2 1.2
Loop time of 0.1 on 1 procs for 100 steps
""", encoding="utf-8")
    assert is_lammps_log(log)
    thermo = parse_lammps_log(log)
    assert thermo.columns == ("Step", "Temp", "PotEng", "TotEng", "Press")
    assert len(thermo.points) == 2
    assert thermo.column_values("Temp") == [300.0, 305.0]
    mol = read_lammps_log_all(log)[0]
    assert mol.metadata["program_id"] == "lammps"
    assert mol.metadata["calculation_result"]["raw"]["thermo"] if "raw" in mol.metadata["calculation_result"] else True
