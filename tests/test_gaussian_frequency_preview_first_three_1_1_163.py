from __future__ import annotations

from pathlib import Path

import pytest

from molecule_editor.core.gaussian_log import GaussianLazyList, read_gaussian_log_all


def _six_mode_freq_log_text() -> str:
    return """
 Entering Link 1 = C:\\G16\\l1.exe PID=123
 ----------------------------------------------------------------------
 #p hf/sto-3g freq
 ----------------------------------------------------------------------
 Water freq preview
 ----------------------------------------------------------------------
 Charge = 0 Multiplicity = 1
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          8           0        0.000000    0.000000    0.000000
      2          1           0        0.957200    0.000000    0.000000
      3          1           0       -0.239600    0.926600    0.000000
 ---------------------------------------------------------------------
 SCF Done:  E(RHF) =  -75.0000000000     A.U. after   8 cycles
 Frequencies --    100.0000   200.0000   300.0000
 Red. masses --      1.0000     1.1000     1.2000
 Frc consts  --      0.5000     0.6000     0.7000
 IR Inten    --     10.0000    20.0000    30.0000
 Atom  AN      X      Y      Z        X      Y      Z        X      Y      Z
   1   8     0.1    0.0    0.0      0.0    0.1    0.0      0.0    0.0    0.1
   2   1    -0.1    0.0    0.0      0.0   -0.1    0.0      0.0    0.0   -0.1
   3   1     0.0    0.0    0.0      0.0    0.0    0.0      0.0    0.0    0.0
 Frequencies --    400.0000   500.0000   600.0000
 Red. masses --      1.3000     1.4000     1.5000
 Frc consts  --      0.8000     0.9000     1.0000
 IR Inten    --     40.0000    50.0000    60.0000
 Atom  AN      X      Y      Z        X      Y      Z        X      Y      Z
   1   8     0.2    0.0    0.0      0.0    0.2    0.0      0.0    0.0    0.2
   2   1    -0.2    0.0    0.0      0.0   -0.2    0.0      0.0    0.0   -0.2
   3   1     0.0    0.0    0.0      0.0    0.0    0.0      0.0    0.0    0.0
 Normal termination of Gaussian
""".lstrip()


def test_gaussian_frequency_preview_loads_first_three_without_resolving_full_list(tmp_path: Path) -> None:
    path = tmp_path / "six_freq.log"
    path.write_text(_six_mode_freq_log_text(), encoding="utf-8")

    mol = read_gaussian_log_all(str(path))[0]

    freqs = mol.metadata["frequencies"]
    assert isinstance(freqs, GaussianLazyList)
    assert freqs.is_resolved is False

    preview = mol.metadata["frequency_preview_modes"]
    assert [mode["index"] for mode in preview] == [1, 2, 3]
    assert [mode["frequency"] for mode in preview] == pytest.approx([100.0, 200.0, 300.0])
    assert len(preview[0]["displacements"]) == 3
    assert mol.metadata["frequency_preview_limit"] == 3
    assert mol.metadata["frequency_preview_truncated"] is True

    assert freqs.is_resolved is False
    assert [mode["frequency"] for mode in freqs] == pytest.approx([100.0, 200.0, 300.0, 400.0, 500.0, 600.0])
    assert freqs.is_resolved is True


def test_gaussian_frequency_preview_parser_is_separate_from_full_frequency_parser(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "six_freq.log"
    path.write_text(_six_mode_freq_log_text(), encoding="utf-8")

    import molecule_editor.core.gaussian_log as glog

    def _fail_full_frequency_parse(*_args, **_kwargs):  # noqa: ANN001, ANN202
        raise AssertionError("full frequency parser must stay lazy during initial Gaussian load")

    monkeypatch.setattr(glog, "_parse_frequencies", _fail_full_frequency_parse)

    mol = read_gaussian_log_all(str(path))[0]

    assert [mode["frequency"] for mode in mol.metadata["frequency_preview_modes"]] == pytest.approx([100.0, 200.0, 300.0])
    assert mol.metadata["frequencies"].is_resolved is False
