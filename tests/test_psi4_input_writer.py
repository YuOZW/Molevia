from pathlib import Path

from molecule_editor.core.calculation_input import CalculationInput, Coordinate, JobStep, JobType, Program
from molecule_editor.core.psi4_input_writer import psi4_input_text, write_psi4_input
from molecule_editor.core.psi4_options import Psi4Options


def test_psi4_input_writer_generates_opt_freq_script(tmp_path: Path) -> None:
    calc = CalculationInput(
        program=Program.PSI4,
        title="h2o",
        charge=0,
        multiplicity=1,
        coordinates=(Coordinate("O", 0, 0, 0), Coordinate("H", 0, 0, 0.96), Coordinate("H", 0.9, 0, -0.3)),
        steps=(JobStep(job_type=JobType.OPT_FREQ, psi4_options=Psi4Options(method="b3lyp", basis="def2-svp", threads=2, memory_gb=4, cubeprop=True)),),
    )
    text = psi4_input_text(calc)
    assert "memory 4 GB" in text
    assert "set_num_threads(2)" in text
    assert "molecule mol" in text
    assert "optimize('b3lyp')" in text
    assert "frequency('b3lyp')" in text
    assert "cubeprop()" in text
    out = write_psi4_input(calc, tmp_path / "h2o.dat")
    assert out.exists()
