from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.calculation_input import JobType
from molecule_editor.core.gaussian_link1 import GaussianLink1Plan, GaussianLink1StepDraft, default_link1_plan
from molecule_editor.gui.app_icon import apply_app_icon


class GaussianLink1EditorDialog(QtWidgets.QDialog):
    planAccepted = QtCore.Signal(object)

    JOB_LABELS = {
        "energy": JobType.ENERGY,
        "optimization": JobType.OPTIMIZATION,
        "frequency": JobType.FREQUENCY,
        "optimization_frequency": JobType.OPT_FREQ,
        "td": JobType.TD,
        "nmr": JobType.NMR,
        "irc": JobType.IRC,
        "scan": JobType.SCAN,
    }

    def __init__(self, title: str, plan: GaussianLink1Plan | None = None, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.setWindowTitle("Gaussian Link1／マルチステップ編集")
        self.resize(760, 420)
        self.plan = plan or default_link1_plan(title)
        outer = QtWidgets.QVBoxLayout(self)
        self.table = QtWidgets.QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["ジョブ", "タイトル接尾辞", "chk", "oldchk", "Geom=Check", "Guess=Read"])
        outer.addWidget(self.table, 1)
        row = QtWidgets.QHBoxLayout()
        add_button = QtWidgets.QPushButton("Step追加")
        remove_button = QtWidgets.QPushButton("Step削除")
        opt_freq_button = QtWidgets.QPushButton("Opt→Freqテンプレート")
        add_button.clicked.connect(self._add_row)
        remove_button.clicked.connect(self._remove_row)
        opt_freq_button.clicked.connect(lambda: self._load_plan(default_link1_plan(title)))
        row.addWidget(add_button)
        row.addWidget(remove_button)
        row.addWidget(opt_freq_button)
        row.addStretch(1)
        outer.addLayout(row)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        self._load_plan(self.plan)

    def _load_plan(self, plan: GaussianLink1Plan) -> None:
        self.table.setRowCount(0)
        for draft in plan.drafts:
            self._add_row(draft)

    def _add_row(self, draft: GaussianLink1StepDraft | None = None) -> None:
        draft = draft or GaussianLink1StepDraft()
        row = self.table.rowCount()
        self.table.insertRow(row)
        job_combo = QtWidgets.QComboBox()
        for label in self.JOB_LABELS:
            job_combo.addItem(label)
        job_combo.setCurrentText(draft.job_type.value)
        self.table.setCellWidget(row, 0, job_combo)
        for col, value in [(1, draft.title_suffix), (2, draft.chk), (3, draft.oldchk)]:
            self.table.setItem(row, col, QtWidgets.QTableWidgetItem(value))
        for col, checked in [(4, draft.use_geom_check), (5, draft.use_guess_read)]:
            item = QtWidgets.QTableWidgetItem()
            item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(QtCore.Qt.CheckState.Checked if checked else QtCore.Qt.CheckState.Unchecked)
            self.table.setItem(row, col, item)

    def _remove_row(self) -> None:
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)

    def current_plan(self) -> GaussianLink1Plan:
        drafts = []
        for row in range(self.table.rowCount()):
            combo = self.table.cellWidget(row, 0)
            job_type = self.JOB_LABELS.get(combo.currentText() if isinstance(combo, QtWidgets.QComboBox) else "optimization", JobType.OPTIMIZATION)
            def text(col: int) -> str:
                item = self.table.item(row, col)
                return item.text().strip() if item is not None else ""
            def checked(col: int) -> bool:
                item = self.table.item(row, col)
                return item is not None and item.checkState() == QtCore.Qt.CheckState.Checked
            drafts.append(GaussianLink1StepDraft(job_type, text(1), text(2), text(3), checked(4), checked(5)))
        return GaussianLink1Plan(tuple(drafts))

    def accept(self) -> None:  # noqa: D401 - Qt override
        self.planAccepted.emit(self.current_plan())
        super().accept()


__all__ = ["GaussianLink1EditorDialog"]
