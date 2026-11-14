from molecule_editor.core.calculation_results import (
    AtomicCharge,
    CalculationEnergy,
    CalculationResults,
    DipoleMoment,
    attach_calculation_results_metadata,
)
from molecule_editor.core.documents import DocumentKind, document_kind_for_molecule
from molecule_editor.core.models import Atom, Molecule


def test_calculation_results_attach_metadata_marks_calculation_document():
    mol = Molecule("x", "x.out", [Atom("H", 0, 0, 0)], source_format="orca_output")
    result = CalculationResults(
        program="ORCA",
        source_path="x.out",
        structures=(mol,),
        energies=(CalculationEnergy(step=1, energy_hartree=-1.0),),
        charges=(AtomicCharge(0, "H", 0.1),),
        dipole=DipoleMoment(1.0, 2.0, 2.0),
    )
    attach_calculation_results_metadata(mol, result)
    assert document_kind_for_molecule(mol) == DocumentKind.CALCULATION
    assert mol.read_only is True
    assert mol.metadata["calculation_result"]["program"] == "ORCA"
    assert mol.metadata["latest_energy_hartree"] == -1.0
    assert mol.metadata["mulliken_charges"] == [0.1]
    assert mol.metadata["dipole_moment_debye"]["magnitude"] == 3.0
