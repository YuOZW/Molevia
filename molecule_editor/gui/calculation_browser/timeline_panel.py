from __future__ import annotations

from typing import Callable, Optional, Sequence

from PySide6 import QtWidgets

from molecule_editor.core.gaussian.models import EnergyPoint
from molecule_editor.core.gaussian.scans import convergence_csv, convergence_metrics_from_molecules, energy_profile_csv, profile_points_for_plot
from molecule_editor.core.models import Molecule
from molecule_editor.gui.calculation_browser.results_table import ResultsTableWidget
from molecule_editor.core.gaussian.models import TableColumn, TableData


class TimelineDialog(QtWidgets.QDialog):
    """Energy/convergence timeline panel for Gaussian opt/IRC/scan jobs."""

    def __init__(
        self,
        molecules: Sequence[Molecule],
        points: Sequence[EnergyPoint],
        point_callback: Optional[Callable[[object], None]] = None,
        parent: Optional[QtWidgets.QWidget] = None,
    ) -> None:
        super().__init__(parent)
        from molecule_editor.gui.app_icon import apply_app_icon
        from molecule_editor.gui.plot_widgets import SimplePlotWidget

        apply_app_icon(self)
        self.setWindowTitle("計算タイムライン")
        self._molecules = list(molecules)
        self._points = list(points)
        self._point_callback = point_callback
        layout = QtWidgets.QVBoxLayout(self)
        tabs = QtWidgets.QTabWidget()

        payloads = [p.molecule for p in self._points]
        plot = SimplePlotWidget(profile_points_for_plot(self._points), "エネルギープロファイル", "Step", "Energy / Hartree", False, payloads, None, self)
        if point_callback is not None:
            plot.pointActivated.connect(point_callback)
        tabs.addTab(plot, "エネルギープロファイル")

        table = TableData(
            title="エネルギープロファイル",
            columns=(
                TableColumn("step", "Step"),
                TableColumn("energy_hartree", "Energy / Hartree"),
                TableColumn("relative_kcal_mol", "Relative / kcal mol^-1"),
                TableColumn("label", "Label"),
            ),
            rows=tuple(_energy_row(p, min((q.energy_hartree for q in self._points), default=0.0)) for p in self._points),
        )
        tabs.addTab(ResultsTableWidget(table, self), "エネルギーテーブル")

        metrics = convergence_metrics_from_molecules(self._molecules)
        metric_table = TableData(
            title="収束",
            columns=(
                TableColumn("step", "Step"),
                TableColumn("name", "Metric"),
                TableColumn("value", "Value"),
                TableColumn("threshold", "Threshold"),
                TableColumn("ok", "OK"),
            ),
            rows=tuple({"step": m.step, "name": m.name, "value": m.value, "threshold": m.threshold, "ok": m.ok} for m in metrics),
        )
        tabs.addTab(ResultsTableWidget(metric_table, self), "収束")
        layout.addWidget(tabs)

        buttons = QtWidgets.QHBoxLayout()
        copy_energy = QtWidgets.QPushButton("エネルギーCSVをコピー")
        copy_energy.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText(energy_profile_csv(self._points)))
        copy_conv = QtWidgets.QPushButton("収束CSVをコピー")
        copy_conv.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText(convergence_csv(metrics)))
        close_button = QtWidgets.QPushButton("閉じる")
        close_button.clicked.connect(self.accept)
        buttons.addWidget(copy_energy)
        buttons.addWidget(copy_conv)
        buttons.addStretch(1)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)
        self.resize(800, 560)


def _energy_row(point: EnergyPoint, e0: float) -> dict:
    return {
        "step": point.step,
        "energy_hartree": point.energy_hartree,
        "relative_kcal_mol": (point.energy_hartree - e0) * 627.509474,
        "label": point.label,
    }
