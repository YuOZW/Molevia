from __future__ import annotations

from molecule_editor.core.coordinate_text_parser import parse_coordinate_text


GAUSSIAN_ORIENTATION = """
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          8           0        0.000000    0.000000    0.117790
      2          1           0        0.000000    0.755453   -0.471161
      3          1           0        0.000000   -0.755453   -0.471161
 ---------------------------------------------------------------------
"""


def test_coordinate_format_combo_does_not_block_auto_parse_1_1_183() -> None:
    parsed = parse_coordinate_text(GAUSSIAN_ORIENTATION, preferred_format="pdb")

    assert parsed.format_key == "gaussian_orientation"
    assert parsed.label == "Gaussian orientation"
    assert [atom.symbol for atom in parsed.molecule.atoms] == ["O", "H", "H"]
