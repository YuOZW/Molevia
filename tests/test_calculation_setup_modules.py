from molecule_editor.gui.calculation_setup.basic_tab import job_type_from_label
from molecule_editor.gui.calculation_setup.execution_tab import default_gaussian_executable, default_xtb_executable
from molecule_editor.core.calculation_input import JobType


def test_job_label_mapping_is_stable():
    assert job_type_from_label("エネルギー計算") == JobType.ENERGY
    assert job_type_from_label("構造最適化＋振動数計算") == JobType.OPT_FREQ
    assert job_type_from_label("unknown") == JobType.OPTIMIZATION


def test_executable_helpers_return_strings_for_missing_tools(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert default_gaussian_executable() == ""
    assert default_xtb_executable(tmp_path) == ""
