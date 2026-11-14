from __future__ import annotations

"""Trajectory playback models and optional Qt viewer.

The model side stays Qt-free so it can be tested without a GUI stack.  The Qt
viewer is loaded only when PySide6 is available and is intentionally thin: it
emits the selected Molecule frame and lets MainWindow perform the actual VTK
update.
"""

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Mapping, Sequence

from molecule_editor.core.models import Molecule
from molecule_editor.core.documents import clone_as_editable_molecule

try:  # Keep model tests runnable without PySide6.
    from PySide6 import QtCore, QtWidgets
except Exception:  # pragma: no cover
    QtCore = None  # type: ignore[assignment]
    QtWidgets = None  # type: ignore[assignment]


@dataclass(frozen=True)
class TrajectoryFrameRecord:
    index: int
    label: str
    molecule: Molecule
    timestep: int | None = None
    time_ps: float | None = None
    energy: float | None = None


@dataclass(frozen=True)
class TrajectoryPlaybackModel:
    frame_count: int
    current_frame: int = 1
    timestep: int | None = None
    time_ps: float | None = None
    frames: tuple[TrajectoryFrameRecord, ...] = ()
    thermo_columns: tuple[str, ...] = ()
    thermo_rows: tuple[dict[str, float], ...] = ()
    source_path: str = ""
    program: str = ""
    play_mode: str = "loop"
    speed: int = 30
    wrap_mode: str = "as_read"

    @classmethod
    def from_molecule(cls, mol: Molecule) -> "TrajectoryPlaybackModel":
        md = mol.metadata or {}
        traj = md.get("trajectory_result") if isinstance(md.get("trajectory_result"), Mapping) else {}
        thermo = _thermo_from_metadata(md)
        return cls(
            frame_count=int(md.get("trajectory_frame_count") or md.get("frame_count") or traj.get("frame_count") or 1),
            current_frame=int(md.get("trajectory_frame_index") or md.get("frame_index") or 1),
            timestep=_optional_int(md.get("trajectory_timestep")),
            time_ps=_optional_float(md.get("trajectory_time_ps")),
            thermo_columns=tuple(str(c) for c in thermo.get("columns", ())),
            thermo_rows=_rows_as_float_dicts(thermo.get("rows", ())),
            source_path=str(traj.get("source_path") or md.get("file_path") or mol.path or ""),
            program=str(traj.get("program") or md.get("program") or md.get("program_id") or ""),
        )

    @classmethod
    def from_molecules(cls, molecules: Sequence[Molecule], active: Molecule | None) -> "TrajectoryPlaybackModel":
        if active is None:
            return cls(frame_count=0)
        frames = trajectory_frames_for_molecule(molecules, active)
        if not frames:
            return cls.from_molecule(active)
        active_index = int((active.metadata or {}).get("trajectory_frame_index") or (active.metadata or {}).get("frame_index") or 1)
        thermo = _thermo_from_metadata(active.metadata or {})
        first_md = frames[0].molecule.metadata or {}
        traj = first_md.get("trajectory_result") if isinstance(first_md.get("trajectory_result"), Mapping) else {}
        return cls(
            frame_count=len(frames),
            current_frame=max(1, min(active_index, len(frames))),
            timestep=_optional_int((active.metadata or {}).get("trajectory_timestep")),
            time_ps=_optional_float((active.metadata or {}).get("trajectory_time_ps")),
            frames=tuple(frames),
            thermo_columns=tuple(str(c) for c in thermo.get("columns", ())),
            thermo_rows=_rows_as_float_dicts(thermo.get("rows", ())),
            source_path=str(traj.get("source_path") or first_md.get("file_path") or frames[0].molecule.path or ""),
            program=str(traj.get("program") or first_md.get("program") or first_md.get("program_id") or ""),
        )

    def clamp_frame(self, value: int) -> int:
        return max(1, min(int(value), max(1, int(self.frame_count))))

    def frame_record(self, value: int | None = None) -> TrajectoryFrameRecord | None:
        if not self.frames:
            return None
        index = self.clamp_frame(self.current_frame if value is None else value)
        for record in self.frames:
            if record.index == index:
                return record
        return self.frames[index - 1] if 0 <= index - 1 < len(self.frames) else None

    def next_frame(self, step: int = 1) -> int:
        if self.frame_count <= 0:
            return 1
        value = self.current_frame + int(step)
        if self.play_mode == "once":
            return self.clamp_frame(value)
        if self.play_mode == "pingpong":
            # Direction state is kept by the Qt viewer; model only clamps here.
            return self.clamp_frame(value)
        return ((value - 1) % self.frame_count) + 1

    def thermo_series(self, column: str) -> tuple[tuple[float, float], ...]:
        out: list[tuple[float, float]] = []
        for row in self.thermo_rows:
            if "Step" in row and column in row:
                out.append((float(row["Step"]), float(row[column])))
        return tuple(out)

    @property
    def has_trajectory(self) -> bool:
        return self.frame_count > 1 or bool(self.frames)

    def summary_text(self) -> str:
        lines = ["Trajectory"]
        if self.program:
            lines.append(f"Program: {self.program}")
        if self.source_path:
            lines.append(f"Source: {self.source_path}")
        lines.append(f"Frames: {self.frame_count}")
        if self.timestep is not None:
            lines.append(f"Current timestep: {self.timestep}")
        if self.time_ps is not None:
            lines.append(f"Current time / ps: {self.time_ps:g}")
        if self.thermo_columns:
            lines.append(f"Thermo列: {', '.join(self.thermo_columns)}")
        return "\n".join(lines).rstrip() + "\n"


def trajectory_model_with_selected_frame(model: TrajectoryPlaybackModel, frame_index: int) -> TrajectoryPlaybackModel:
    """Return ``model`` with the selected/current frame synchronized.

    This is intentionally Qt-free so the trajectory dialog, workflow bottom
    panel, and context-menu actions can share one frame-selection model for
    Gaussian optimization histories, LAMMPS trajectories, and multi XYZ/SDF
    documents.
    """

    selected = model.clamp_frame(frame_index)
    record = model.frame_record(selected)
    return replace(
        model,
        current_frame=selected,
        timestep=None if record is None else record.timestep,
        time_ps=None if record is None else record.time_ps,
    )


def trajectory_energy_points(model: TrajectoryPlaybackModel) -> tuple[tuple[float, float], ...]:
    """Return ``(frame_index, energy_hartree)`` points for plotting.

    Energy values come from per-frame metadata and are deliberately independent
    of the file parser that produced the frames.  This gives multi XYZ/SDF and
    Gaussian optimization logs the same viewer API.
    """

    points: list[tuple[float, float]] = []
    for record in model.frames:
        if record.energy is None:
            continue
        points.append((float(record.index), float(record.energy)))
    return tuple(points)


def trajectory_frame_rows(model: TrajectoryPlaybackModel) -> list[dict[str, Any]]:
    """Return table rows synchronized with the current selected frame."""

    rows: list[dict[str, Any]] = []
    for record in model.frames:
        rows.append(
            {
                "frame": record.index,
                "label": record.label,
                "energy_hartree": record.energy,
                "time_ps": record.time_ps,
                "timestep": record.timestep,
                "selected": record.index == model.current_frame,
            }
        )
    return rows


def extract_trajectory_frame_as_editable_copy(model: TrajectoryPlaybackModel, frame_index: int | None = None) -> Molecule | None:
    """Create an editable molecule copy from the selected trajectory frame."""

    record = model.frame_record(model.current_frame if frame_index is None else frame_index)
    if record is None:
        return None
    clone = clone_as_editable_molecule(record.molecule)
    clone.metadata.update(
        {
            "trajectory_extracted_frame_index": int(record.index),
            "trajectory_extracted_timestep": record.timestep,
            "trajectory_extracted_time_ps": record.time_ps,
            "trajectory_extracted_source_path": model.source_path,
            "trajectory_extracted_program": model.program,
        }
    )
    clone.comment = (clone.comment + f"; extracted trajectory frame {record.index}").strip("; ")
    return clone


def _optional_int(value: Any) -> int | None:
    try:
        if value is None:
            return None
        return int(float(value))
    except Exception:
        return None


def _optional_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except Exception:
        return None


def _thermo_from_metadata(metadata: Mapping[str, Any]) -> Mapping[str, Any]:
    thermo = metadata.get("thermo")
    if isinstance(thermo, Mapping):
        return thermo
    traj = metadata.get("trajectory_result")
    if isinstance(traj, Mapping) and isinstance(traj.get("thermo"), Mapping):
        return traj["thermo"]
    return {}


def _rows_as_float_dicts(rows: Any) -> tuple[dict[str, float], ...]:
    out: list[dict[str, float]] = []
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes, bytearray)):
        return ()
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        converted: dict[str, float] = {}
        for key, value in row.items():
            try:
                converted[str(key)] = float(value)
            except Exception:
                continue
        if converted:
            out.append(converted)
    return tuple(out)


def _trajectory_source_key(mol: Molecule) -> tuple[str, str]:
    md = mol.metadata or {}
    traj = md.get("trajectory_result") if isinstance(md.get("trajectory_result"), Mapping) else {}
    source = str(traj.get("source_path") or md.get("file_path") or mol.path or "")
    program = str(traj.get("program") or md.get("program_id") or md.get("program") or "")
    return (source, program.lower())


def trajectory_frames_for_molecule(molecules: Sequence[Molecule], active: Molecule) -> tuple[TrajectoryFrameRecord, ...]:
    key = _trajectory_source_key(active)
    if not key[0]:
        return ()
    records: list[TrajectoryFrameRecord] = []
    for mol in molecules:
        md = mol.metadata or {}
        if _trajectory_source_key(mol) != key:
            continue
        frame_index = _optional_int(md.get("trajectory_frame_index") or md.get("frame_index"))
        if frame_index is None:
            continue
        timestep = _optional_int(md.get("trajectory_timestep"))
        time_ps = _optional_float(md.get("trajectory_time_ps"))
        energy = _optional_float(md.get("latest_energy_hartree") or (md.get("trajectory_properties") or {}).get("energy")) if isinstance(md.get("trajectory_properties"), Mapping) else _optional_float(md.get("latest_energy_hartree"))
        label_parts = [f"Frame {frame_index}"]
        if timestep is not None:
            label_parts.append(f"step {timestep}")
        records.append(TrajectoryFrameRecord(frame_index, " / ".join(label_parts), mol, timestep=timestep, time_ps=time_ps, energy=energy))
    return tuple(sorted(records, key=lambda rec: rec.index))


def trajectory_export_plan(model: TrajectoryPlaybackModel, directory: str | Path) -> list[dict[str, Any]]:
    root = Path(directory)
    plan: list[dict[str, Any]] = []
    for record in model.frames:
        plan.append({
            "frame": record.index,
            "file": str(root / f"frame_{record.index:05d}.png"),
            "label": record.label,
            "timestep": record.timestep,
            "time_ps": record.time_ps,
        })
    return plan


if QtWidgets is not None:

    class TrajectoryViewerDialog(QtWidgets.QDialog):  # type: ignore[misc]
        frameRequested = QtCore.Signal(object)  # type: ignore[union-attr]
        editableFrameRequested = QtCore.Signal(object)  # type: ignore[union-attr]
        exportFramesRequested = QtCore.Signal(object)  # type: ignore[union-attr]

        def __init__(self, model: TrajectoryPlaybackModel, parent: QtWidgets.QWidget | None = None) -> None:
            super().__init__(parent)
            self.model = model
            self._direction = 1
            self._timer = QtCore.QTimer(self)
            self._timer.timeout.connect(self._advance)
            self.setWindowTitle("トラジェクトリビューア")
            self.resize(760, 540)
            layout = QtWidgets.QVBoxLayout(self)
            self.summary = QtWidgets.QPlainTextEdit(model.summary_text())
            self.summary.setReadOnly(True)
            self.summary.setMaximumHeight(120)
            layout.addWidget(self.summary)

            controls = QtWidgets.QHBoxLayout()
            self.play_button = QtWidgets.QPushButton("再生")
            self.play_button.setObjectName("trajectory_play_button")
            self.play_button.clicked.connect(self._toggle_play)
            controls.addWidget(self.play_button)
            self.frame_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
            self.frame_slider.setObjectName("trajectory_frame_slider")
            self.frame_slider.setRange(1, max(1, model.frame_count))
            self.frame_slider.setValue(model.clamp_frame(model.current_frame))
            self.frame_slider.valueChanged.connect(self._frame_changed)
            controls.addWidget(self.frame_slider, 1)
            self.frame_label = QtWidgets.QLabel()
            self.frame_label.setObjectName("trajectory_frame_label")
            controls.addWidget(self.frame_label)
            layout.addLayout(controls)

            settings = QtWidgets.QFormLayout()
            self.mode_combo = QtWidgets.QComboBox()
            self.mode_combo.addItem("1回", "once")
            self.mode_combo.addItem("ループ", "loop")
            self.mode_combo.addItem("往復", "pingpong")
            idx = self.mode_combo.findData(model.play_mode)
            if idx >= 0:
                self.mode_combo.setCurrentIndex(idx)
            settings.addRow("再生モード", self.mode_combo)
            self.speed_spin = QtWidgets.QSpinBox()
            self.speed_spin.setObjectName("trajectory_speed_spin")
            self.speed_spin.setRange(1, 120)
            self.speed_spin.setValue(max(1, min(120, int(model.speed))))
            settings.addRow("再生速度", self.speed_spin)
            self.thermo_combo = QtWidgets.QComboBox()
            for col in model.thermo_columns:
                if col != "Step":
                    self.thermo_combo.addItem(col, col)
            self.thermo_combo.currentIndexChanged.connect(lambda _i: self._update_thermo_table())
            settings.addRow("Thermo列", self.thermo_combo)
            layout.addLayout(settings)

            self.frame_table = QtWidgets.QTableWidget()
            self.frame_table.setObjectName("trajectory_frame_table")
            self.frame_table.setAlternatingRowColors(True)
            self.frame_table.itemSelectionChanged.connect(self._frame_table_selection_changed)
            layout.addWidget(self.frame_table, 1)
            self._update_frame_table()

            self.energy_plot = None
            energy_points = list(trajectory_energy_points(model))
            if energy_points:
                try:
                    from molecule_editor.gui.plot_widgets import SimplePlotWidget

                    payloads = [record.molecule for record in model.frames if record.energy is not None]
                    self.energy_plot = SimplePlotWidget(
                        energy_points,
                        "Energy plot",
                        "Frame",
                        "Energy / Hartree",
                        False,
                        payloads,
                        None,
                        True,
                        True,
                        self,
                    )
                    self.energy_plot.setObjectName("trajectory_energy_plot")
                    self.energy_plot.pointActivated.connect(self._energy_plot_point_activated)
                    layout.addWidget(self.energy_plot, 1)
                except Exception:
                    self.energy_plot = None

            self.thermo_table = QtWidgets.QTableWidget()
            self.thermo_table.setColumnCount(2)
            self.thermo_table.setHorizontalHeaderLabels(["ステップ", "値"])
            self.thermo_table.setAlternatingRowColors(True)
            layout.addWidget(self.thermo_table, 1)
            self._update_thermo_table()

            buttons = QtWidgets.QHBoxLayout()
            extract_button = QtWidgets.QPushButton("現在のフレームを抽出")
            extract_button.setObjectName("trajectory_extract_frame_button")
            extract_button.clicked.connect(self._extract_current_frame)
            export_button = QtWidgets.QPushButton("フレーム連番書き出し設定...")
            export_button.clicked.connect(self._export_plan)
            close_button = QtWidgets.QPushButton("閉じる")
            close_button.clicked.connect(self.accept)
            buttons.addWidget(extract_button)
            buttons.addWidget(export_button)
            buttons.addStretch(1)
            buttons.addWidget(close_button)
            layout.addLayout(buttons)
            self._update_frame_label()

        def _interval_ms(self) -> int:
            return max(15, int(round(1000.0 / max(1, int(self.speed_spin.value())))))

        def _toggle_play(self) -> None:
            if self._timer.isActive():
                self._timer.stop()
                self.play_button.setText("再生")
            else:
                self._timer.start(self._interval_ms())
                self.play_button.setText("一時停止")

        def _advance(self) -> None:
            mode = str(self.mode_combo.currentData() or "loop")
            cur = int(self.frame_slider.value())
            nxt = cur + self._direction
            if mode == "once":
                if nxt > self.model.frame_count:
                    self._timer.stop()
                    self.play_button.setText("再生")
                    nxt = self.model.frame_count
            elif mode == "pingpong":
                if nxt > self.model.frame_count or nxt < 1:
                    self._direction *= -1
                    nxt = cur + self._direction
            else:
                if nxt > self.model.frame_count:
                    nxt = 1
            self.frame_slider.setValue(self.model.clamp_frame(nxt))
            if self._timer.isActive():
                self._timer.setInterval(self._interval_ms())

        def _frame_changed(self, value: int) -> None:
            self.model = trajectory_model_with_selected_frame(self.model, value)
            record = self.model.frame_record(value)
            if record is not None:
                self.frameRequested.emit(record.molecule)
            self._update_frame_label()
            self._update_frame_table_selection()
            self._update_energy_plot_selection(record.molecule if record is not None else None)

        def _update_frame_label(self) -> None:
            value = int(self.frame_slider.value())
            record = self.model.frame_record(value)
            if record is None:
                self.frame_label.setText(f"{value}/{max(1, self.model.frame_count)}")
                return
            extra = f" step {record.timestep}" if record.timestep is not None else ""
            self.frame_label.setText(f"{record.index}/{max(1, self.model.frame_count)}{extra}")


        def _update_frame_table(self) -> None:
            rows = trajectory_frame_rows(self.model)
            columns = ["frame", "label", "energy_hartree", "time_ps", "timestep", "selected"]
            self.frame_table.setColumnCount(len(columns))
            self.frame_table.setHorizontalHeaderLabels(columns)
            self.frame_table.setRowCount(len(rows))
            for row_idx, row in enumerate(rows):
                for col_idx, key in enumerate(columns):
                    value = row.get(key, "")
                    if value is None:
                        text = ""
                    elif isinstance(value, float):
                        text = f"{value:.10g}"
                    else:
                        text = str(value)
                    item = QtWidgets.QTableWidgetItem(text)
                    item.setData(QtCore.Qt.ItemDataRole.UserRole, int(row.get("frame") or row_idx + 1))
                    item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
                    self.frame_table.setItem(row_idx, col_idx, item)
            self.frame_table.resizeColumnsToContents()
            self._update_frame_table_selection()

        def _update_frame_table_selection(self) -> None:
            table = getattr(self, "frame_table", None)
            if table is None:
                return
            blocker = QtCore.QSignalBlocker(table)
            try:
                table.clearSelection()
                for row_idx in range(table.rowCount()):
                    item = table.item(row_idx, 0)
                    if item is None:
                        continue
                    if int(item.data(QtCore.Qt.ItemDataRole.UserRole) or 0) == int(self.model.current_frame):
                        table.selectRow(row_idx)
                        break
            finally:
                del blocker

        def _frame_table_selection_changed(self) -> None:
            items = self.frame_table.selectedItems()
            if not items:
                return
            item = items[0]
            frame = int(item.data(QtCore.Qt.ItemDataRole.UserRole) or self.frame_slider.value())
            if frame != int(self.frame_slider.value()):
                self.frame_slider.setValue(self.model.clamp_frame(frame))

        def _energy_plot_point_activated(self, payload: object) -> None:
            if isinstance(payload, Molecule):
                md = payload.metadata or {}
                frame = _optional_int(md.get("trajectory_frame_index") or md.get("frame_index"))
                if frame is not None:
                    self.frame_slider.setValue(self.model.clamp_frame(frame))
                    return
                self.frameRequested.emit(payload)

        def _update_energy_plot_selection(self, molecule: Molecule | None) -> None:
            plot = getattr(self, "energy_plot", None)
            if plot is not None and molecule is not None:
                try:
                    plot.set_selected_payload(molecule)
                except Exception:
                    pass

        def _extract_current_frame(self) -> None:
            clone = extract_trajectory_frame_as_editable_copy(self.model, int(self.frame_slider.value()))
            if clone is not None:
                self.editableFrameRequested.emit(clone)

        def _update_thermo_table(self) -> None:
            column = str(self.thermo_combo.currentData() or "") if self.thermo_combo.count() else ""
            series = self.model.thermo_series(column) if column else ()
            self.thermo_table.setRowCount(len(series))
            for row_idx, (step, value) in enumerate(series):
                for col_idx, data in enumerate((step, value)):
                    item = QtWidgets.QTableWidgetItem(f"{data:.10g}")
                    item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
                    self.thermo_table.setItem(row_idx, col_idx, item)
            self.thermo_table.resizeColumnsToContents()

        def _export_plan(self) -> None:
            directory = QtWidgets.QFileDialog.getExistingDirectory(self, "Export trajectory frame sequence plan")
            if not directory:
                return
            plan = trajectory_export_plan(self.model, directory)
            text = "frame\tfile\tlabel\ttimestep\ttime_ps\n"
            for row in plan:
                text += f"{row['frame']}\t{row['file']}\t{row['label']}\t{row.get('timestep') or ''}\t{row.get('time_ps') or ''}\n"
            path = Path(directory) / "trajectory_frame_plan.tsv"
            path.write_text(text, encoding="utf-8")
            self.exportFramesRequested.emit(plan)
            try:
                from molecule_editor.gui.message_boxes import safe_warning

                safe_warning(self, "トラジェクトリビューア", f"{path} に書き出しました")
            except Exception:
                pass

        def closeEvent(self, event):  # noqa: ANN001
            self._timer.stop()
            super().closeEvent(event)

else:
    TrajectoryViewerDialog = None  # type: ignore[assignment]
