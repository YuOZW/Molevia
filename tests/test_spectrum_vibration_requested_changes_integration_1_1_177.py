from __future__ import annotations

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from molecule_editor.core.gaussian.models import ExcitedState, FrequencyMode
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.calculation_browser.actions import CalculationBrowserDialogActionsMixin
from molecule_editor.gui.calculation_browser.spectrum_panel import make_frequency_spectrum_dialog, make_td_spectrum_dialog
from molecule_editor.gui.main_window_constants import FREQUENCY_ROLE, GAUSSIAN_FREQUENCY_TREE_KINDS
from molecule_editor.gui.main_window_tree_selection import MainWindowTreeSelectionMixin
from molecule_editor.gui.plot_widgets import CombinedSpectrumPlotWidget


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class _Timer:
    def isActive(self):  # noqa: N802 - Qt API spelling
        return False


class _TreeSelectionWindow(MainWindowTreeSelectionMixin):
    def __init__(self) -> None:
        self._animation_timer = _Timer()
        self._animation_molecules = []
        self.start_calls: list[tuple[Molecule, dict]] = []
        self.stop_calls: list[bool] = []
        self.display_calls: list[Molecule] = []

    def _stop_frequency_animation(self, restore: bool = True) -> None:
        self.stop_calls.append(bool(restore))

    def _start_frequency_animation(self, mol: Molecule, freq: dict) -> None:
        self.start_calls.append((mol, freq))

    def _display_molecule_from_tree(self, mol: Molecule, reset_camera: bool = False) -> None:
        self.display_calls.append(mol)

    def _apply_current_force_arrows(self) -> None:
        return None

    def _apply_current_dipole_arrow(self) -> None:
        return None

    def _update_tool_area(self, item) -> None:  # noqa: ANN001
        return None

    def _refresh_side_texts(self) -> None:
        return None

    def _sync_energy_plot_selection(self, mol: Molecule) -> None:
        return None


class _StatusBar:
    def __init__(self) -> None:
        self.messages: list[tuple[str, int]] = []

    def showMessage(self, message: str, timeout: int = 0) -> None:  # noqa: N802 - Qt API spelling
        self.messages.append((message, int(timeout)))


class _PeakWindow(CalculationBrowserDialogActionsMixin):
    def __init__(self, mol: Molecule) -> None:
        self.tree = QtWidgets.QTreeWidget()
        self.view = type("View", (), {"molecule": mol})()
        self.status_bar = _StatusBar()
        self.start_calls: list[tuple[Molecule, dict]] = []

    def _job_molecules_for(self, mol: Molecule):  # noqa: ANN001
        return [mol]

    def _start_frequency_animation(self, mol: Molecule, freq: dict) -> None:
        self.start_calls.append((mol, freq))

    def statusBar(self):  # noqa: N802 - Qt API spelling
        return self.status_bar


def _freq_molecule() -> Molecule:
    return Molecule(
        name="freq",
        path="freq.log",
        source_format="gaussian_log",
        atoms=[Atom("H", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 1.0)],
        metadata={
            "frequencies": [
                {
                    "index": idx,
                    "frequency": 1000.0 + idx,
                    "ir_intensity": float(idx),
                    "raman_activity": float(idx * 2),
                    "displacements": [(0.1 * idx, 0.0, 0.0), (0.0, 0.1 * idx, 0.0)],
                }
                for idx in range(1, 6)
            ]
        },
    )


def test_frequency_tree_preview_selection_and_hidden_peak_selection_start_animation(qapp) -> None:  # noqa: ANN001
    assert "gaussian_frequency_preview" in GAUSSIAN_FREQUENCY_TREE_KINDS
    mol = _freq_molecule()
    freq = mol.metadata["frequencies"][0]
    item = QtWidgets.QTreeWidgetItem(["Freq.1: 1001.0000"])
    item.setData(0, FREQUENCY_ROLE, freq)

    tree_window = _TreeSelectionWindow()
    tree_window._apply_tree_selection_display(item, mol, "gaussian_frequency_preview")
    assert tree_window.display_calls == [mol]
    assert tree_window.start_calls == [(mol, freq)]
    assert tree_window.stop_calls == []

    peak_window = _PeakWindow(mol)
    peak_window._select_frequency_by_index(5)
    assert len(peak_window.start_calls) == 1
    called_mol, called_freq = peak_window.start_calls[0]
    assert called_mol is mol
    assert called_freq["index"] == 5
    assert len(called_freq["displacements"]) == 2


def _tab_labels(dialog) -> list[str]:  # noqa: ANN001
    return [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())]


def _assert_combined_dialog_controls(dialog, fwhm_label: str, step_label: str) -> None:  # noqa: ANN001
    plots = dialog.findChildren(CombinedSpectrumPlotWidget)
    assert len(plots) == 1
    assert dialog.plot is plots[0]
    assert _tab_labels(dialog) == ["スペクトル", "ピーク"]
    assert "Sticks" not in _tab_labels(dialog)
    assert "Broadened" not in _tab_labels(dialog)

    sticks_box = dialog.findChild(QtWidgets.QCheckBox, "spectrum_show_sticks_box")
    broadened_box = dialog.findChild(QtWidgets.QCheckBox, "spectrum_show_broadened_box")
    assert sticks_box is not None
    assert broadened_box is not None
    assert sticks_box.isChecked() is True
    assert broadened_box.isChecked() is True

    fwhm_spin = dialog.findChild(QtWidgets.QDoubleSpinBox, "spectrum_broadening_fwhm_spin")
    step_spin = dialog.findChild(QtWidgets.QDoubleSpinBox, "spectrum_broadening_step_spin")
    assert fwhm_spin is not None
    assert step_spin is not None
    assert dialog.findChild(QtWidgets.QLabel, "spectrum_broadening_fwhm_label").text() == fwhm_label
    assert dialog.findChild(QtWidgets.QLabel, "spectrum_broadening_step_label").text() == step_label

    broadened_before = list(dialog.plot.broadened_points)
    step_spin.setValue(step_spin.value() * 2.0)
    assert dialog.plot.broadened_points != broadened_before

    sticks_box.setChecked(False)
    assert dialog.plot.show_sticks is False
    assert dialog.plot.show_broadened is True
    broadened_box.setChecked(False)
    assert dialog.plot.show_broadened is False
    assert dialog.plot.visible_series_count() == 0


def test_ir_raman_and_td_spectra_share_combined_visibility_and_broadening_ui(qapp) -> None:  # noqa: ANN001
    modes = [
        FrequencyMode(index=1, frequency_cm1=1000.0, ir_intensity=2.0, raman_activity=1.0),
        FrequencyMode(index=2, frequency_cm1=1100.0, ir_intensity=1.5, raman_activity=2.5),
    ]
    states = [
        ExcitedState(index=1, energy_ev=2.0, oscillator_strength=0.3),
        ExcitedState(index=2, energy_ev=3.0, oscillator_strength=0.7),
    ]
    dialogs = [
        (make_frequency_spectrum_dialog(modes, "ir"), "FWHM", "Step"),
        (make_frequency_spectrum_dialog(modes, "raman"), "FWHM", "Step"),
        (make_td_spectrum_dialog(states), "FWHM / eV", "Step / eV"),
    ]
    try:
        for dialog, fwhm_label, step_label in dialogs:
            _assert_combined_dialog_controls(dialog, fwhm_label, step_label)
    finally:
        for dialog, _fwhm_label, _step_label in dialogs:
            dialog.close()
