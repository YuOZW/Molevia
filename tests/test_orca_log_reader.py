from pathlib import Path

from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.document_io import read_structure_documents
from molecule_editor.core.documents import DocumentKind
from molecule_editor.core.orca_log import is_orca_output, read_orca_output_all

ORCA_TEXT = """
                         O   R   C   A
Program Version 5.0.0
Total Charge           Charge       0
Multiplicity           Mult         1
CARTESIAN COORDINATES (ANGSTROEM)
---------------------------------
C      0.000000     0.000000     0.000000
O      1.200000     0.000000     0.000000
H     -0.600000     0.900000     0.000000
---------------------------------
FINAL SINGLE POINT ENERGY     -113.123456789
CARTESIAN COORDINATES (ANGSTROEM)
---------------------------------
C      0.010000     0.000000     0.000000
O      1.210000     0.000000     0.000000
H     -0.610000     0.900000     0.000000
---------------------------------
FINAL SINGLE POINT ENERGY     -113.223456789
VIBRATIONAL FREQUENCIES
-----------------------
  1:       100.00 cm**-1
  2:      1700.00 cm**-1
IR SPECTRUM
------------
  1   100.00   0.0   2.5
  2  1700.00   0.0  12.5
MULLIKEN ATOMIC CHARGES
-----------------------
   0 C :  0.100000
   1 O : -0.200000
   2 H :  0.100000
Total Dipole Moment    0.100000   0.200000   0.300000
ORCA TERMINATED NORMALLY
"""


def test_orca_reader_reads_trajectory_and_properties(tmp_path: Path):
    path = tmp_path / "orca.out"
    path.write_text(ORCA_TEXT, encoding="utf-8")
    assert is_orca_output(str(path))
    mols = read_orca_output_all(str(path))
    assert len(mols) == 2
    final = mols[-1]
    assert final.source_format == "orca_output"
    assert final.metadata["latest_energy_hartree"] == -113.223456789
    assert len(final.metadata["frequencies"]) == 2
    assert final.metadata["frequencies"][1]["ir_intensity"] == 12.5
    assert final.metadata["mulliken_charges"] == [0.1, -0.2, 0.1]
    assert final.metadata["dipole_moment_debye"]["z"] == 0.3


def test_orca_document_io_can_return_all_frames(tmp_path: Path):
    path = tmp_path / "orca.log"
    path.write_text(ORCA_TEXT, encoding="utf-8")
    docs = read_structure_documents(path, options=DocumentLoadOptions(read_intermediate_geometries=True))
    assert len(docs) == 2
    assert all(doc.kind == DocumentKind.CALCULATION for doc in docs)
