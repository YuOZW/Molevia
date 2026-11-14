from __future__ import annotations

import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6 import QtCore

from molecule_editor.core.models import Atom, CubeData, Molecule
from molecule_editor.core.volumetric import VolumeGrid
from molecule_editor.gui.mo_compute_worker import MoComputeController


def _wait_until(predicate, timeout: float = 2.0) -> None:
    app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 20)
        if predicate():
            return
        time.sleep(0.002)
    raise AssertionError("timed out")


def _cube(index: int) -> CubeData:
    grid = VolumeGrid(
        dimensions=(2, 2, 2), origin=(0.0, 0.0, 0.0),
        axes=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        values=np.full(8, index, dtype=np.float32),
    )
    return CubeData(path=str(index), image=None, scalar_range=grid.scalar_range, kind="molecular_orbital", label=str(index), grid=grid)


def test_only_latest_pending_request_runs_after_active_worker() -> None:
    calls: list[int] = []

    def compute(_mol, orbital, _options):
        index = int(orbital["index"])
        calls.append(index)
        if index == 1:
            time.sleep(0.05)
        return _cube(index)

    controller = MoComputeController(compute=compute)
    results = []
    controller.resultReady.connect(results.append)
    mol = Molecule(name="x", path="", atoms=[Atom("H", 0.0, 0.0, 0.0)])
    one = controller.request(mol, {"index": 1, "spin": "Restricted"}, {})
    two = controller.request(mol, {"index": 2, "spin": "Restricted"}, {})
    three = controller.request(mol, {"index": 3, "spin": "Restricted"}, {})

    assert two.queued is True
    assert three.queued is True
    assert three.replaced_request_id == two.request_id
    _wait_until(lambda: len(results) == 2)

    assert calls == [1, 3]
    assert results[0].request_id == one.request_id and results[0].stale is True
    assert results[1].request_id == three.request_id and results[1].stale is False
    controller.shutdown()
