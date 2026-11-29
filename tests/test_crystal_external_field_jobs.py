from __future__ import annotations

import threading
import time

import pytest
from PySide6 import QtCore

from molecule_editor.core.parser_progress import check_parser_cancelled, report_parser_progress
from molecule_editor.gui.crystal_external_field_jobs import ExternalFieldController
from tests.qt_test_utils import make_qt_app
from tests.test_crystal_packing_jobs import _molecule


def _wait(predicate):
    app = QtCore.QCoreApplication.instance()
    end = time.monotonic() + 3
    while time.monotonic() < end:
        app.processEvents(QtCore.QEventLoop.AllEvents, 10)
        if predicate():
            return
        threading.Event().wait(.001)
    raise AssertionError("External field job did not complete")


@pytest.fixture
def controller_factory():
    make_qt_app()
    controllers, gates = [], []

    def create(compute, **options):
        controller = ExternalFieldController(compute=compute, **options)
        controllers.append(controller)
        return controller

    create.gates = gates
    yield create
    for gate in gates:
        gate.set()
    for controller in controllers:
        controller.shutdown()
        assert controller._pool.waitForDone(3000)


def test_external_field_worker_detaches_input_and_rejects_changed_structure(controller_factory):
    entered, release = threading.Event(), threading.Event()
    controller_factory.gates.append(release)
    captured = {}

    def compute(source, operation, payload, options):
        captured.update(source=source, payload=payload, thread=threading.get_ident())
        entered.set()
        assert release.wait(2)
        report_parser_progress(options, "surface", current=1, total=1)
        return {"id": "mesh", "settings": payload["settings"]}

    molecule = _molecule()
    payload = {"path": "test.cube", "settings": {"isovalue": .5}}
    controller = controller_factory(compute)
    results, threads, progress = [], [], []
    controller.resultReady.connect(lambda result: (results.append(result), threads.append(threading.get_ident())))
    controller.progressChanged.connect(lambda *args: progress.append(args))
    controller.request(molecule, "import", payload)
    _wait(entered.is_set)
    payload["settings"]["isovalue"] = 9
    molecule.atoms[0].x += 1
    release.set()
    _wait(lambda: bool(results))
    assert captured["source"] is not molecule
    assert captured["source"].atoms[0].x == 1
    assert captured["payload"]["settings"]["isovalue"] == .5
    assert captured["thread"] != threading.get_ident() and threads == [threading.get_ident()]
    assert results[0].stale and not results[0].cancelled and progress


def test_external_field_latest_request_cancels_old_and_suppresses_intermediate(controller_factory):
    entered, release = threading.Event(), threading.Event()
    controller_factory.gates.append(release)
    calls = []

    def compute(source, operation, payload, options):
        calls.append(payload["version"])
        if payload["version"] == 1:
            entered.set()
            assert release.wait(2)
            check_parser_cancelled(options, phase="surface")
        return {"id": str(payload["version"])}

    controller = controller_factory(compute)
    results = []
    controller.resultReady.connect(results.append)
    molecule = _molecule()
    controller.request(molecule, "import", {"version": 1})
    _wait(entered.is_set)
    controller.request(molecule, "import", {"version": 2})
    controller.request(molecule, "import", {"version": 3})
    release.set()
    _wait(lambda: not controller.is_running())
    assert calls == [1, 3]
    assert results[0].cancelled and results[0].stale
    assert results[1].layer["id"] == "3" and not results[1].stale


def test_job_requested_during_result_notification_stays_active(controller_factory):
    molecule = _molecule()
    controller = controller_factory(lambda source, operation, payload, options: {"id": payload["id"]})
    events = []

    def completed(result):
        layer_id = result.layer["id"]
        events.append(layer_id)
        if layer_id == "first":
            controller.request(molecule, "import", {"id": "second"})

    controller.resultReady.connect(completed)
    controller.idle.connect(lambda: events.append("idle"))
    controller.request(molecule, "import", {"id": "first"})
    _wait(lambda: not controller.is_running())
    assert events == ["first", "second", "idle"]


def test_hirshfeld_result_discards_calculation_after_target_selection_changes(controller_factory):
    entered, release = threading.Event(), threading.Event()
    controller_factory.gates.append(release)
    selection = [0]

    def compute(_molecule, _operation, _payload, _options):
        entered.set()
        assert release.wait(2)
        return {"id": "hirshfeld"}

    controller = controller_factory(compute, selected_atoms=lambda: selection)
    results = []
    controller.resultReady.connect(results.append)
    controller.request(_molecule(), "hirshfeld_import", {"selection": (0,)})
    _wait(entered.is_set)
    selection[:] = [1]
    release.set()
    _wait(lambda: not controller.is_running())
    assert len(results) == 1 and results[0].stale
