import pytest

pytestmark = pytest.mark.performance

from pathlib import Path

from molecule_editor.core.molecule_io import read_sdf_all

MOL = """water
  Molevia

  3  2  0  0  0  0            999 V2000
    0.0000    0.0000    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0
    0.9572    0.0000    0.0000 H   0  0  0  0  0  0  0  0  0  0  0  0
   -0.2400    0.9273    0.0000 H   0  0  0  0  0  0  0  0  0  0  0  0
  1  2  1  0  0  0  0
  1  3  1  0  0  0  0
M  END
$$$$
"""


def test_multi_record_sdf_loading_smoke(tmp_path: Path) -> None:
    path = tmp_path / "many.sdf"
    path.write_text(MOL * 25, encoding="utf-8")
    molecules = read_sdf_all(str(path))
    assert len(molecules) == 25
    assert all(len(m.atoms) == 3 for m in molecules)
