from __future__ import annotations

from pathlib import Path

import numpy as np

from molecule_editor.core.cube_math import CubeMathOperationPlan
from molecule_editor.core.cube_math_workflow import (
    BINARY_CUBE_MATH_OPERATIONS,
    CUBE_MATH_OPERATION_LABELS,
    describe_volume_entry,
    execute_cube_math_entries,
)
from molecule_editor.core.models import CubeData
from molecule_editor.core.volume_cache import VolumeCache
from molecule_editor.core.volumetric import VolumeGrid

ROOT = Path(__file__).resolve().parents[1]


def _cube(label: str, values, *, origin=(0.0, 0.0, 0.0)) -> CubeData:
    grid = VolumeGrid(
        dimensions=(2, 2, 2),
        origin=origin,
        axes=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        values=np.asarray(values, dtype=np.float32),
    )
    return CubeData(path=f"{label}.cube", image=None, scalar_range=grid.scalar_range, kind="scalar", label=label, grid=grid)


def _entries():
    cache = VolumeCache()
    left = cache.put_cube(_cube("A", np.arange(8)), source_id="calc-A", label="A")
    right = cache.put_cube(_cube("B", np.ones(8) * 2.0), source_id="calc-B", label="B")
    return left, right


def test_cube_math_operation_labels_are_japanese_and_binary_set_is_explicit() -> None:
    assert CUBE_MATH_OPERATION_LABELS["add"] == "加算 A + B"
    assert CUBE_MATH_OPERATION_LABELS["subtract"] == "差分 A - B"
    assert CUBE_MATH_OPERATION_LABELS["density_difference"] == "電子密度差"
    assert CUBE_MATH_OPERATION_LABELS["spin_density_difference"] == "スピン密度差"
    assert CUBE_MATH_OPERATION_LABELS["multiply"] == "乗算 A × B"
    assert CUBE_MATH_OPERATION_LABELS["scale"] == "定数倍"
    assert CUBE_MATH_OPERATION_LABELS["normalize"] == "正規化"
    assert CUBE_MATH_OPERATION_LABELS["clip"] == "範囲クリップ"
    assert BINARY_CUBE_MATH_OPERATIONS == frozenset({"add", "subtract", "density_difference", "spin_density_difference", "multiply"})


def test_volume_entry_description_exposes_grid_geometry_range_and_memory() -> None:
    left, _right = _entries()
    info = describe_volume_entry(left)
    assert info.dimensions == (2, 2, 2)
    assert info.origin == (0.0, 0.0, 0.0)
    assert info.axes[0] == (1.0, 0.0, 0.0)
    assert info.scalar_range == (0.0, 7.0)
    assert "2x2x2" in info.memory_message


def test_execute_cube_math_entries_builds_result_without_mutating_inputs() -> None:
    left, right = _entries()
    a_before = left.cube.grid.values.copy()
    b_before = right.cube.grid.values.copy()
    prepared = execute_cube_math_entries(
        CubeMathOperationPlan("subtract", left_label="A", right_label="B"),
        left,
        right,
        result_label="差分テスト",
    )
    assert prepared.cube.label == "差分テスト"
    assert np.allclose(prepared.cube.grid.values, np.arange(8) - 2.0)
    assert np.array_equal(left.cube.grid.values, a_before)
    assert np.array_equal(right.cube.grid.values, b_before)
    assert prepared.provenance.input_a_key == left.key.as_text()
    assert prepared.provenance.input_b_key == right.key.as_text()
    assert prepared.provenance.operation == "subtract"
    assert not prepared.provenance.resampled
    assert prepared.cube.render_options["cube_math"]["operation"] == "subtract"


def test_cube_math_dialog_source_contains_full_workflow_controls_and_action_signals() -> None:
    text = (ROOT / "molecule_editor" / "gui" / "cube_math_dialog.py").read_text(encoding="utf-8")
    for label in (
        "Volume A",
        "Volume B",
        "演算",
        "定数倍係数",
        "正規化目標値",
        "クリップ最小値",
        "クリップ最大値",
        "格子が異なる場合にBをAへ再サンプリング",
        "結果ラベル",
        "結果をボリューム管理へ追加",
        "結果を表示",
        "Cubeとして保存",
    ):
        assert label in text
    assert "resultAddRequested = QtCore.Signal(object)" in text
    assert "resultDisplayRequested = QtCore.Signal(object)" in text
    assert "resultSaveRequested = QtCore.Signal(object)" in text
    assert "QMessageBox" in text
