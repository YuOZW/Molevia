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
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _app().processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 20)
        if predicate():
            return
        time.sleep(0.002)
    raise AssertionError("timed out waiting for async MO worker")


def _cube(index: int) -> CubeData:
    grid = VolumeGrid(
        dimensions=(2, 2, 2),
        origin=(0.0, 0.0, 0.0),
        axes=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        values=np.full(8, index, dtype=np.float32),
    )
    return CubeData(path=str(index), image=None, scalar_range=grid.scalar_range, kind="molecular_orbital", label=str(index), grid=grid)


def test_old_worker_result_is_marked_stale_and_latest_result_wins() -> None:
    def compute(_mol, orbital, _options):
        time.sleep(0.04 if orbital["index"] == 1 else 0.005)
        return _cube(int(orbital["index"]))

    controller = MoComputeController(compute=compute)
    results = []
    controller.resultReady.connect(results.append)
    mol = Molecule(name="x", path="", atoms=[Atom("H", 0.0, 0.0, 0.0)])
    first = controller.request(mol, {"index": 1, "spin": "Restricted"}, {})
    second = controller.request(mol, {"index": 2, "spin": "Restricted"}, {})
    assert second.queued is True

    _wait_until(lambda: len(results) == 2)
    by_id = {result.request_id: result for result in results}
    assert by_id[first.request_id].stale is True
    assert by_id[second.request_id].stale is False
    assert by_id[second.request_id].cube.label == "2"
    controller.shutdown()


def test_geometry_change_marks_inflight_result_stale_even_without_new_request() -> None:
    def compute(_mol, orbital, _options):
        time.sleep(0.04)
        return _cube(int(orbital["index"]))

    controller = MoComputeController(compute=compute)
    results = []
    controller.resultReady.connect(results.append)
    mol = Molecule(name="x", path="", atoms=[Atom("H", 0.0, 0.0, 0.0)])
    controller.request(mol, {"index": 1, "spin": "Restricted"}, {})
    mol.atoms[0].x = 0.5

    _wait_until(lambda: len(results) == 1)
    assert results[0].stale is True
    controller.shutdown()


def test_invalidate_prevents_inflight_result_from_becoming_current() -> None:
    def compute(_mol, orbital, _options):
        time.sleep(0.03)
        return _cube(int(orbital["index"]))

    controller = MoComputeController(compute=compute)
    results = []
    controller.resultReady.connect(results.append)
    mol = Molecule(name="x", path="", atoms=[Atom("H", 0.0, 0.0, 0.0)])
    controller.request(mol, {"index": 1, "spin": "Restricted"}, {})
    controller.invalidate()

    _wait_until(lambda: len(results) == 1)
    assert results[0].stale is True
    controller.shutdown()
