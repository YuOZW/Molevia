from __future__ import annotations

import pytest

from PySide6 import QtWidgets

from molecule_editor.core.gaussian.models import EnergyPoint, SpectrumPoint, TableColumn, TableData
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.calculation_browser.animation_controls import AnimationControlsWidget
from molecule_editor.gui.calculation_browser.results_table import ResultsTableWidget
from molecule_editor.gui.calculation_browser.spectrum_panel import SpectrumDialog
from molecule_editor.gui.calculation_browser.timeline_panel import TimelineDialog
from tests.qt_test_utils import make_qt_app


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(disable_vtk_render=True)


def test_results_table_widget_csv(qt_app) -> None:
    table = TableData(
        title="Test",
        columns=(TableColumn("a", "A"), TableColumn("b", "B")),
        rows=({"a": 1, "b": 2.5},),
    )
    widget = ResultsTableWidget(table)
    try:
        assert widget.rowCount() == 1
        assert "A,B" in widget.to_csv()
    finally:
        widget.close()


def test_spectrum_dialog_imports_and_holds_points(qt_app) -> None:
    table = TableData(
        title="Peaks",
        columns=(TableColumn("index", "Index"), TableColumn("x", "X")),
        rows=({"index": 1, "x": 100.0},),
    )
    dialog = SpectrumDialog(
        "Spectrum",
        "x",
        "y",
        [SpectrumPoint(100.0, 1.0, 1)],
        [SpectrumPoint(99.0, 0.5, 1), SpectrumPoint(100.0, 1.0, 1)],
        table,
    )
    try:
        assert dialog.windowTitle() == "Spectrum"
    finally:
        dialog.close()


def test_timeline_dialog_imports(qt_app) -> None:
    mol = Molecule(name="m", path="calc.log", atoms=[Atom("H", 0, 0, 0)], metadata={"optimization_step": 1})
    dialog = TimelineDialog([mol], [EnergyPoint(1, -1.0, "Opt.1", molecule=mol)])
    try:
        assert dialog.windowTitle() == "計算タイムライン"
    finally:
        dialog.close()


def test_animation_controls_widget_settings(qt_app) -> None:
    widget = AnimationControlsWidget()
    try:
        widget.set_settings("pingpong", True, 41)
        assert widget.settings() == ("pingpong", True, 41)
        widget.set_running(True)
        assert widget.toggle_button.property("running") is True
    finally:
        widget.close()
