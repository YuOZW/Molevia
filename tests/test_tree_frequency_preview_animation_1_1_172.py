from __future__ import annotations

import pytest

QtCore = pytest.importorskip("PySide6.QtCore")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.main_window_constants import FREQUENCY_ROLE, GAUSSIAN_FREQUENCY_TREE_KINDS
from molecule_editor.gui.main_window_tree_selection import MainWindowTreeSelectionMixin


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class _Timer:
    def isActive(self):  # noqa: N802 - Qt API spelling
        return False


class _Window(MainWindowTreeSelectionMixin):
    def __init__(self) -> None:
        self._animation_timer = _Timer()
        self._animation_molecules = []
        self.stop_calls: list[bool] = []
        self.start_calls: list[tuple[Molecule, dict]] = []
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


def _molecule() -> Molecule:
    return Molecule(
        name="freq",
        path="freq.log",
        atoms=[Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 1.0)],
        source_format="gaussian_log",
    )


def test_frequency_tree_kind_set_includes_preview_items() -> None:
    assert "gaussian_frequency" in GAUSSIAN_FREQUENCY_TREE_KINDS
    assert "gaussian_frequency_preview" in GAUSSIAN_FREQUENCY_TREE_KINDS


def test_selecting_gaussian_frequency_preview_starts_vibration_animation(qapp) -> None:  # noqa: ANN001
    window = _Window()
    mol = _molecule()
    freq = {
        "index": 1,
        "frequency": 1234.5,
        "displacements": [(0.1, 0.0, 0.0), (0.0, 0.1, 0.0)],
    }
    item = QtWidgets.QTreeWidgetItem(["Freq.1: 1234.5000"])
    item.setData(0, FREQUENCY_ROLE, freq)

    window._apply_tree_selection_display(item, mol, "gaussian_frequency_preview")

    assert window.stop_calls == []
    assert window.display_calls == [mol]
    assert window.start_calls == [(mol, freq)]


def test_selecting_non_frequency_item_stops_existing_vibration_animation(qapp) -> None:  # noqa: ANN001
    window = _Window()
    mol = _molecule()
    item = QtWidgets.QTreeWidgetItem(["Step 1"])

    window._apply_tree_selection_display(item, mol, "gaussian_step")

    assert window.stop_calls == [True]
    assert window.start_calls == []
