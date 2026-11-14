from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from PySide6 import QtWidgets

from molecule_editor.core.models import CubeData
from molecule_editor.core.slice_plane import ContourSet, VolumeSlice, contour_slice, slice_volume
from molecule_editor.core.volume_analysis import cube_to_volume_grid
from molecule_editor.gui.app_icon import apply_app_icon


@dataclass(frozen=True)
class VolumeSlicePreview:
    volume_slice: VolumeSlice
    contours: ContourSet
    message: str


class VolumeSliceDialogModel:
    def make_preview(self, cube: CubeData, *, axis: str = "z", index: Optional[int] = None, levels: Sequence[float] = (0.0,)) -> VolumeSlicePreview:
        sl = slice_volume(cube_to_volume_grid(cube), axis=axis, index=index)  # type: ignore[arg-type]
        contours = contour_slice(sl, levels)
        return VolumeSlicePreview(sl, contours, f"slice {sl.axis}={sl.coordinate:.4g}, contours={len(contours.polylines)}")


class VolumeSliceDialog(QtWidgets.QDialog):
    def __init__(self, model: Optional[VolumeSliceDialogModel] = None, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.model = model or VolumeSliceDialogModel()
        self.setWindowTitle("ボリュームスライス／等高線")
        self.resize(520, 240)
        layout = QtWidgets.QVBoxLayout(self)
        label = QtWidgets.QLabel("VolumeGridの断面・等高線プレビューを作成します。XY/YZ/ZXプリセットから段階的に拡張します。")
        label.setWordWrap(True)
        layout.addWidget(label)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
