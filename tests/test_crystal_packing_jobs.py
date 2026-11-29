from __future__ import annotations

import threading
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6 import QtCore

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.parser_progress import check_parser_cancelled, report_parser_progress
from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.gui.crystal_packing_jobs import CrystalPackingController
from tests.qt_test_utils import make_qt_app


BOUNDS = ((0, 1),) * 3


def _molecule() -> Molecule:
    source = CrystalStructure(
        "test", "", UnitCell.from_parameters(10, 10, 10, 90, 90, 90),
        [CrystalSite("C1", "C", np.array([0.1, 0.2, 0.3]))],
        [SymmetryOperation(0, np.eye(3), np.zeros(3), "x,y,z")],
    )
    return Molecule("test", "", [Atom("C", 1, 2, 3)], source_format="cif", read_only=True,
                    metadata={"crystal_structure": source, "crystal_view": True})


def _wait_until(predicate, *, timeout: float = 3.0) -> None:
    app = QtCore.QCoreApplication.instance()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 10)
        if predicate():
            return
        threading.Event().wait(0.001)
    raise AssertionError("Crystal packing did not reach the expected completion state.")


@pytest.fixture
def make_controller():
    make_qt_app()
    controllers = []
    gates = []

    def factory(compute=None, *, environment_compute=None, is_current=None):
        controller = CrystalPackingController(compute=compute, environment_compute=environment_compute, is_current=is_current)
        controllers.append(controller)
        return controller

    factory.gates = gates
    yield factory
    for gate in gates:
        gate.set()
    for controller in controllers:
        controller.shutdown()
        assert controller._pool.waitForDone(3000)
    QtCore.QCoreApplication.instance().processEvents()


def test_worker_uses_detached_crystal_and_commits_on_gui_thread(make_controller):
    entered, release = threading.Event(), threading.Event()
    make_controller.gates.append(release)
    observed = {}
    original = _molecule()

    def compute(crystal, bounds, *, inclusion, color_by_molecule, options):
        observed["source"] = crystal
        observed["thread"] = threading.get_ident()
        entered.set()
        assert release.wait(2)
        report_parser_progress(options, "fractional_packing", current=1, total=1)
        return Molecule("result", "", [Atom("C", *crystal.sites_asym[0].frac)])

    controller = make_controller(compute)
    result_threads, results, progress = [], [], []
    controller.resultReady.connect(lambda result: (result_threads.append(threading.get_ident()), results.append(result)))
    controller.progressChanged.connect(lambda *args: progress.append(args))
    request_id = controller.request(original, BOUNDS)
    _wait_until(entered.is_set)
    assert observed["source"] is not original.metadata["crystal_structure"]
    original.metadata["crystal_structure"].sites_asym[0].frac[0] = 0.7
    release.set()
    _wait_until(lambda: len(results) == 1)

    assert observed["thread"] != threading.get_ident()
    assert result_threads == [threading.get_ident()]
    assert progress == [(request_id, 1, 1, "fractional_packing")]
    assert results[0].packing.atoms[0].x == 0.1
    assert results[0].stale
    assert not results[0].cancelled


def test_newer_request_replaces_pending_and_cancels_active_worker(make_controller):
    entered, release = threading.Event(), threading.Event()
    make_controller.gates.append(release)
    calls = []
    original = _molecule()

    def compute(crystal, bounds, *, inclusion, color_by_molecule, options):
        calls.append(inclusion)
        if inclusion == "centroid":
            entered.set()
            assert release.wait(2)
            check_parser_cancelled(options, phase="unit_representatives")
        return Molecule(inclusion, "", [Atom("C", 1, 2, 3)])

    controller = make_controller(compute)
    results = []
    controller.resultReady.connect(results.append)
    first = controller.request(original, BOUNDS, "centroid")
    _wait_until(entered.is_set)
    controller.request(original, BOUNDS, "any")
    latest = controller.request(original, BOUNDS, "all")
    release.set()
    _wait_until(lambda: not controller.is_running())

    assert calls == ["centroid", "all"]
    assert [result.request_id for result in results] == [first, latest]
    assert results[0].cancelled and results[0].stale
    assert not results[1].cancelled and not results[1].stale
    assert results[1].packing.name == "all"


@pytest.mark.parametrize("change", ["display", "document"])
def test_scene_or_document_change_makes_completed_result_stale(make_controller, change):
    entered, release = threading.Event(), threading.Event()
    make_controller.gates.append(release)
    original = _molecule()
    active = [original]

    def compute(_crystal, _bounds, *, options, **_arguments):
        entered.set()
        assert release.wait(2)
        return Molecule("result", "", [Atom("C", 1, 2, 3)])

    controller = make_controller(compute, is_current=lambda molecule: active[0] is molecule)
    results = []
    controller.resultReady.connect(results.append)
    controller.request(original, BOUNDS)
    _wait_until(entered.is_set)
    if change == "display":
        original.metadata["crystal_figure_state"] = {"hydrogen_mode": "none"}
    else:
        active[0] = _molecule()
    release.set()
    _wait_until(lambda: len(results) == 1)
    assert results[0].stale
    assert not results[0].cancelled


def test_cancel_token_is_observed_while_worker_is_computing(make_controller):
    entered = threading.Event()
    original = _molecule()

    def compute(_crystal, _bounds, *, options, **_arguments):
        entered.set()
        deadline = time.monotonic() + 2
        while not options.parser_cancel_token.is_cancelled() and time.monotonic() < deadline:
            threading.Event().wait(0.001)
        check_parser_cancelled(options, phase="fractional_packing_translate")

    controller = make_controller(compute)
    results = []
    controller.resultReady.connect(results.append)
    controller.request(original, BOUNDS)
    _wait_until(entered.is_set)
    controller.cancel()
    _wait_until(lambda: len(results) == 1)
    assert results[0].cancelled
    assert results[0].packing is None
    assert not controller.is_running()


def test_shutdown_rejects_pending_work_and_suppresses_result_commit(make_controller):
    entered, release = threading.Event(), threading.Event()
    make_controller.gates.append(release)

    def compute(_crystal, _bounds, *, options, **_arguments):
        entered.set()
        assert release.wait(2)
        return _molecule()

    controller = make_controller(compute)
    results = []
    controller.resultReady.connect(results.append)
    controller.request(_molecule(), BOUNDS)
    _wait_until(entered.is_set)
    controller.shutdown()
    release.set()
    _wait_until(lambda: not controller.is_running())
    assert results == []
    with pytest.raises(RuntimeError, match="closed"):
        controller.request(_molecule(), BOUNDS)


@pytest.mark.parametrize("generations", [None, 2])
def test_environment_request_freezes_source_selection_and_parameters(make_controller, generations):
    entered, release = threading.Event(), threading.Event()
    make_controller.gates.append(release)
    original = _molecule()
    original.metadata["crystal_instances"] = [{"site_index": 0, "symop_index": 0, "cell_shift": [0, 0, 0]}]
    selected, kinds = [0], {"hbond"}
    captured = {}

    def compute(source, seeds, *, radius, generations, interaction_types, color_by_molecule, options):
        captured.update(source=source, seeds=seeds, radius=radius, generations=generations, types=interaction_types)
        entered.set()
        assert release.wait(2)
        return Molecule("environment", "", list(source.atoms))

    controller = make_controller(environment_compute=compute)
    results = []
    controller.resultReady.connect(results.append)
    controller.request_environment(original, selected, radius=9, generations=generations, interaction_types=kinds)
    _wait_until(entered.is_set)
    selected.clear()
    kinds.add("short_contact")
    original.metadata["crystal_instances"][0]["cell_shift"][0] = 2
    release.set()
    _wait_until(lambda: len(results) == 1)

    assert captured["source"] is not original
    assert captured["source"].metadata["crystal_structure"] is not original.metadata["crystal_structure"]
    assert captured["source"].metadata["crystal_instances"][0]["cell_shift"] == [0, 0, 0]
    assert captured["seeds"] == (0,)
    assert captured["radius"] == 9.0
    assert captured["generations"] == generations
    assert captured["types"] == frozenset({"hbond"})
    assert not results[0].reset_camera
    assert results[0].stale


def test_current_contact_search_runs_in_worker_without_replacing_display(make_controller, monkeypatch):
    from molecule_editor.crystal import figure_state

    main_thread = threading.get_ident()
    original = _molecule()
    rows = [{"source": "cif_reported", "atoms": (0,)}]
    calls = []

    def find_contacts(source, kinds, *, options):
        calls.append((source, kinds, threading.get_ident()))
        assert options.parser_cancel_token is not None
        return rows

    monkeypatch.setattr(figure_state, "analyze_crystal_figure_contacts", find_contacts)
    controller = make_controller()
    results = []
    controller.resultReady.connect(results.append)
    controller.request_environment(original, (), radius=0, interaction_types={"hbond"}, contact_analysis="current")
    _wait_until(lambda: len(results) == 1)
    [(source, kinds, thread)] = calls
    assert source is not original and thread != main_thread
    assert kinds == {"hbond"}
    [result] = results
    assert result.molecule is original and result.packing is None
    assert result.analyzed_contacts == (frozenset({"hbond"}), rows, [])
    assert not result.error and not result.stale and not result.cancelled
