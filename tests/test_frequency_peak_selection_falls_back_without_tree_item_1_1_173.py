from __future__ import annotations

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.calculation_browser.actions import CalculationBrowserDialogActionsMixin


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class _StatusBar:
    def __init__(self) -> None:
        self.messages: list[tuple[str, int]] = []

    def showMessage(self, message: str, timeout: int = 0) -> None:  # noqa: N802 - Qt API spelling
        self.messages.append((message, int(timeout)))


class _View:
    def __init__(self, mol: Molecule) -> None:
        self.molecule = mol


class _Window(CalculationBrowserDialogActionsMixin):
    def __init__(self, mol: Molecule) -> None:
        self.tree = QtWidgets.QTreeWidget()
        self.view = _View(mol)
        self.status_bar = _StatusBar()
        self.start_calls: list[tuple[Molecule, dict]] = []

    def _job_molecules_for(self, mol: Molecule):  # noqa: ANN001
        return [mol]

    def _start_frequency_animation(self, mol: Molecule, freq: dict) -> None:
        self.start_calls.append((mol, freq))

    def statusBar(self):  # noqa: N802 - Qt API spelling
        return self.status_bar


class _Dialog:
    def __init__(self) -> None:
        self.show_called = False
        self.raise_called = False
        self.activate_called = False

    def show(self) -> None:
        self.show_called = True

    def raise_(self) -> None:
        self.raise_called = True

    def activateWindow(self) -> None:  # noqa: N802 - Qt API spelling
        self.activate_called = True


def _molecule() -> Molecule:
    frequencies = []
    for idx in range(1, 6):
        frequencies.append(
            {
                "index": idx,
                "frequency": 1000.0 + idx,
                "ir_intensity": 10.0 * idx,
                "raman_activity": 2.0 * idx,
                "displacements": [(0.1 * idx, 0.0, 0.0), (0.0, 0.1 * idx, 0.0)],
            }
        )
    return Molecule(
        name="freq",
        path="freq.log",
        source_format="gaussian_log",
        atoms=[Atom("H", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 1.0)],
        metadata={"frequencies": frequencies},
    )


def test_frequency_peak_selection_falls_back_to_full_modes_when_tree_item_is_absent(qapp) -> None:  # noqa: ANN001
    mol = _molecule()
    window = _Window(mol)

    window._select_frequency_by_index(4)

    assert len(window.start_calls) == 1
    called_mol, freq = window.start_calls[0]
    assert called_mol is mol
    assert freq["index"] == 4
    assert freq["frequency"] == 1004.0
    assert len(freq["displacements"]) == 2


def test_ir_peak_callback_starts_frequency_animation_for_hidden_mode(qapp, monkeypatch) -> None:  # noqa: ANN001
    mol = _molecule()
    window = _Window(mol)
    captured: dict[str, object] = {}
    dialog = _Dialog()

    def fake_make_frequency_spectrum_dialog(modes, kind, peak_callback=None, parent=None, scale_factor=1.0):  # noqa: ANN001
        captured["modes"] = list(modes)
        captured["kind"] = kind
        captured["peak_callback"] = peak_callback
        captured["parent"] = parent
        captured["scale_factor"] = scale_factor
        return dialog

    import molecule_editor.gui.calculation_browser.spectrum_panel as spectrum_panel

    monkeypatch.setattr(spectrum_panel, "make_frequency_spectrum_dialog", fake_make_frequency_spectrum_dialog)

    window._show_ir_spectrum_dialog()
    assert captured["kind"] == "ir"
    assert dialog.show_called and dialog.raise_called and dialog.activate_called

    captured["peak_callback"](5)  # type: ignore[index,operator]

    assert len(window.start_calls) == 1
    _mol, freq = window.start_calls[0]
    assert _mol is mol
    assert freq["index"] == 5
    assert freq["frequency"] == 1005.0


def test_raman_peak_callback_starts_frequency_animation_for_hidden_mode(qapp, monkeypatch) -> None:  # noqa: ANN001
    mol = _molecule()
    window = _Window(mol)
    captured: dict[str, object] = {}
    dialog = _Dialog()

    def fake_make_frequency_spectrum_dialog(modes, kind, peak_callback=None, parent=None, scale_factor=1.0):  # noqa: ANN001
        captured["kind"] = kind
        captured["peak_callback"] = peak_callback
        return dialog

    import molecule_editor.gui.calculation_browser.spectrum_panel as spectrum_panel

    monkeypatch.setattr(spectrum_panel, "make_frequency_spectrum_dialog", fake_make_frequency_spectrum_dialog)

    window._show_raman_spectrum_dialog()
    assert captured["kind"] == "raman"

    captured["peak_callback"](4)  # type: ignore[index,operator]

    assert len(window.start_calls) == 1
    _mol, freq = window.start_calls[0]
    assert _mol is mol
    assert freq["index"] == 4
    assert freq["raman_activity"] == 8.0
