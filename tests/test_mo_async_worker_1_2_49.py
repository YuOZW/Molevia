from __future__ import annotations

import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6 import QtCore

from molecule_editor.core.models import Atom, CubeData, Molecule
from molecule_editor.core.volumetric import VolumeGrid
from molecule_editor.gui.mo_compute_worker import MoComputeController


def _app() -> QtCore.QCoreApplication:
    return QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])


def _wait_until(predicate, timeout: float = 2.0) -> None:
    app = _app()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 20)
        if predicate():
            return
        time.sleep(0.002)
    raise AssertionError("timed out waiting for async MO worker")


def _mol() -> Molecule:
    return Molecule(name="async", path="", atoms=[Atom("H", 0.0, 0.0, 0.0)])


def _orbital(index: int) -> dict:
    return {"index": index, "spin": "Restricted", "rank": f"MO {index}"}


def _cube(index: int) -> CubeData:
    grid = VolumeGrid(
        dimensions=(2, 2, 2),
        origin=(0.0, 0.0, 0.0),
        axes=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        values=np.full(8, float(index), dtype=np.float32),
    )
    return CubeData(path=f"mo-{index}", image=None, scalar_range=grid.scalar_range, kind="molecular_orbital", label=f"MO {index}", grid=grid)


def test_mo_worker_cache_hit_skips_second_compute() -> None:
    calls: list[int] = []

    def compute(_mol, orbital, _options):
        calls.append(int(orbital["index"]))
        return _cube(int(orbital["index"]))

    controller = MoComputeController(compute=compute)
    results = []
    controller.resultReady.connect(results.append)
    mol = _mol()
    first = controller.request(mol, _orbital(1), {"grid_spacing": 0.5})
    assert first.started and not first.cache_hit
    _wait_until(lambda: len(results) == 1)
    second = controller.request(mol, _orbital(1), {"grid_spacing": 0.5})

    assert second.cache_hit is True
    assert second.cube is results[0].cube
    assert calls == [1]
    controller.shutdown()


def test_same_active_mo_request_is_deduplicated() -> None:
    calls: list[int] = []

    def compute(_mol, orbital, _options):
        calls.append(int(orbital["index"]))
        time.sleep(0.04)
        return _cube(int(orbital["index"]))

    controller = MoComputeController(compute=compute)
    results = []
    controller.resultReady.connect(results.append)
    mol = _mol()
    first = controller.request(mol, _orbital(2), {})
    second = controller.request(mol, _orbital(2), {})

    assert second.deduplicated is True
    assert second.request_id == first.request_id
    _wait_until(lambda: len(results) == 1)
    assert calls == [2]
    assert results[0].stale is False
    controller.shutdown()
