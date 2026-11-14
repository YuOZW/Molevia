from pathlib import Path

from molecule_editor.gui.calculation_setup.execution_tab import default_lammps_executable, default_psi4_executable


def test_default_local_program_detectors_exist(monkeypatch) -> None:
    monkeypatch.setattr("molecule_editor.gui.calculation_setup.execution_tab.shutil.which", lambda name: f"/bin/{name}" if name in {"psi4", "lmp"} else None)
    assert default_psi4_executable() == "/bin/psi4"
    assert default_lammps_executable() == "/bin/lmp"


def test_calculation_setup_local_execution_uses_psi4_and_lammps_preferences() -> None:
    source = Path("molecule_editor/gui/calculation_setup/execution_controller.py").read_text(encoding="utf-8")
    assert "_default_psi4_executable" in source
    assert "_default_lammps_executable" in source
    assert 'program in {"Gaussian"}' in source or 'program == "Gaussian"' in source
