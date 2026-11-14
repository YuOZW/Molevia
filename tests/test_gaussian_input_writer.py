from molecule_editor.core.calculation_input import (
    CalculationInput,
    Coordinate,
    GaussianOptions,
    JobStep,
    JobType,
    Link0Options,
    ModRedundantBlock,
    Program,
    SCFOptions,
    TDOptions,
)
from molecule_editor.core.gaussian_input_writer import gaussian_input_text
from molecule_editor.core.gaussian_keywords import route_section


def test_gaussian_writer_builds_route_link0_coordinates_and_modredundant():
    options = GaussianOptions(
        method="B3LYP-D3BJ",
        basis="6-31G(d)",
        dispersion="なし",
        solvent_method="SMD",
        solvent="water",
        opt_option="CalcFC",
        population="Pop=Full",
        guess="Guess=Read",
        td=TDOptions(enabled=True, nstates=12, root=2, spin="Singlets"),
        scf=SCFOptions(convergence="XQC", max_cycles=256),
        link0=Link0Options(chk="sample", oldchk="old.chk", nprocshared=8, memory_gb=16),
        modredundant=ModRedundantBlock.from_text("B 1 2 S 20 0.05"),
        additional_input=("custom basis block",),
    )
    calc = CalculationInput(
        program=Program.GAUSSIAN,
        title="ethanol",
        charge=0,
        multiplicity=1,
        coordinates=(Coordinate("C", 0, 0, 0), Coordinate("O", 1.2, 0, 0)),
        steps=(JobStep(job_type=JobType.OPTIMIZATION, gaussian_options=options),),
    )

    text = gaussian_input_text(calc)

    assert "%chk=sample.chk" in text
    assert "%oldchk=old.chk" in text
    assert "%nprocshared=8" in text
    assert "%mem=16GB" in text
    assert "#p B3LYP/6-31G(d) Opt=(CalcFC,ModRedundant)" in text
    assert "EmpiricalDispersion=GD3BJ" in text
    assert "SCRF=(SMD,Solvent=water)" in text
    assert "TD=(NStates=12,Root=2,Singlets)" in text
    assert "SCF=(XQC,MaxCycle=256)" in text
    assert "Pop=Full" in text
    assert "Guess=Read" in text
    assert "0 1" in text
    assert "C" in text and "0.000000" in text
    assert "B 1 2 S 20 0.05" in text
    assert "custom basis block" in text


def test_route_section_supports_irc_keyword():
    options = GaussianOptions(irc_direction="Reverse", irc_maxpoints=72)
    assert route_section(JobType.IRC, options).endswith("IRC=(CalcFC,Reverse,MaxPoints=72)")
