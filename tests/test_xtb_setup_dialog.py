from __future__ import annotations

import pytest

from molecule_editor.core.calculation_profiles import profile_from_calculation_input
from molecule_editor.core.models import Atom, Molecule


@pytest.fixture(scope="module")
def qt_app():
    from tests.qt_test_utils import make_qt_app

    yield make_qt_app(require_vtk=False, disable_vtk_render=True)


def _dialog():
    from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

    dialog = CalculationSetupDialog(
        Molecule(name="water", path="water.xyz", atoms=[Atom("O", 0, 0, 0), Atom("H", 0.9, 0, 0), Atom("H", -0.2, 0.9, 0)])
    )
    dialog.program_combo.setCurrentText("xTB")
    return dialog


def test_xtb_setup_dialog_controls_write_constraints_and_md_to_preview(qt_app) -> None:  # noqa: ANN001
    dialog = _dialog()
    try:
        dialog.xtb_constraints_edit.setPlainText("distance: 1, 2, auto")
        dialog.xtb_md_enabled_check.setChecked(True)
        dialog.xtb_md_temperature_spin.setValue(325)
        preview = dialog._build_xtb_input_text()
        assert "$constrain\ndistance: 1, 2, auto\n$end" in preview
        assert "--md --temp 325 --time 5 --step 1 --dump 50" in preview
    finally:
        dialog.close()


def test_xtb_setup_profile_roundtrip_preserves_constraints_and_md(qt_app) -> None:  # noqa: ANN001
    dialog = _dialog()
    try:
        dialog.xtb_constraints_edit.setPlainText("distance: 1, 2, auto")
        dialog.xtb_md_enabled_check.setChecked(True)
        dialog.xtb_md_temperature_spin.setValue(325)
        profile = profile_from_calculation_input(dialog._current_calculation_input(), name="xTB beta")
        dialog.xtb_constraints_edit.clear()
        dialog.xtb_md_enabled_check.setChecked(False)
        dialog._apply_profile_settings(profile.settings)
        assert dialog.xtb_constraints_edit.toPlainText() == "distance: 1, 2, auto"
        assert dialog.xtb_md_enabled_check.isChecked()
        assert dialog.xtb_md_temperature_spin.value() == 325
    finally:
        dialog.close()
