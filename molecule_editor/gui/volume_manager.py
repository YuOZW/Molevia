from __future__ import annotations

"""Volume cache management models and lightweight Qt dialog."""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.models import CubeData, Molecule
from molecule_editor.core.volume_cache import VolumeCache, VolumeCacheEntry, molecule_volume_source_id, orbital_shortcuts_from_analysis
from molecule_editor.gui.app_icon import apply_app_icon


@dataclass(frozen=True)
class VolumeManagerRow:
    label: str
    kind: str
    dimensions: tuple[int, int, int]
    scalar_range: tuple[float, float]
    memory: str
    note: str = ""


class VolumeManagerModel:
    def __init__(self, cache: Optional[VolumeCache] = None) -> None:
        self.cache = cache if cache is not None else VolumeCache()

    def register_current_cube(self, mol: Molecule, cube: CubeData, *, note: str = "") -> VolumeCacheEntry:
        return self.cache.put_cube(
            cube,
            source_id=molecule_volume_source_id(mol),
            kind=cube.kind,
            label=cube.label or Path(cube.path or "volume").stem,
            note=note,
        )

    def rows(self) -> list[VolumeManagerRow]:
        rows = []
        for entry in self.cache.entries():
            rows.append(VolumeManagerRow(
                label=entry.key.as_text(),
                kind=entry.key.kind,
                dimensions=entry.dimensions,
                scalar_range=entry.scalar_range,
                memory=entry.memory_message,
                note=entry.note,
            ))
        return rows

    def orbital_shortcuts(self, mol: Molecule) -> list[str]:
        analysis = mol.metadata.get("orbital_analysis") or mol.metadata.get("fchk") or {}
        return [s.label for s in orbital_shortcuts_from_analysis(analysis)]


class VolumeManagerDialog(QtWidgets.QDialog):
    cubeSelected = QtCore.Signal(object)

    def __init__(self, mol: Molecule, model: Optional[VolumeManagerModel] = None, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.molecule = mol
        self.model = model or VolumeManagerModel()
        self.setWindowTitle("ボリューム／グリッド管理")
        self.resize(720, 360)
        layout = QtWidgets.QVBoxLayout(self)
        self.table = QtWidgets.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["ラベル", "種類", "寸法", "範囲", "メモリ"])
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)
        btns = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)
        self.refresh()

    def refresh(self) -> None:
        rows = self.model.rows()
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            values = [
                row.label,
                row.kind,
                "x".join(str(v) for v in row.dimensions),
                f"{row.scalar_range[0]:.4g} .. {row.scalar_range[1]:.4g}",
                row.memory,
            ]
            for c, value in enumerate(values):
                self.table.setItem(r, c, QtWidgets.QTableWidgetItem(str(value)))
