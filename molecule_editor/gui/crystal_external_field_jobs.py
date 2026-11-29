"""Cancellable external-field work with detached data and GUI-thread results."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, replace
import json
import time
from typing import Callable

from PySide6 import QtCore

from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.parser_progress import ParserCancellationToken, ParserCancelledError
from molecule_editor.gui.crystal_packing_jobs import _scene_signature, _snapshot_crystal


def _signature(molecule: Molecule):
    layers = [*(molecule.metadata.get("crystal_external_fields") or ()), *(molecule.metadata.get("crystal_analysis_layers") or ())]
    return _scene_signature(molecule), tuple((row.get("id"), row.get("revision", 0),
                                            json.dumps(row.get("settings") or {}, sort_keys=True)) for row in layers)


@dataclass(frozen=True)
class ExternalFieldResult:
    request_id: int
    molecule: Molecule
    layer: dict | None = None
    error: str = ""
    cancelled: bool = False
    stale: bool = False
    issues: tuple = ()
    signature: tuple | None = None
    selection: tuple[int, ...] | None = None
    operation: str = ""


@dataclass(frozen=True)
class _Request:
    request_id: int
    molecule: Molecule
    signature: tuple
    source: Molecule
    operation: str
    payload: dict
    token: ParserCancellationToken


class _Signals(QtCore.QObject):
    progress = QtCore.Signal(int, int, int, str)
    finished = QtCore.Signal(object)


def _compute(source, operation, payload, options):
    from molecule_editor.crystal.external_field import read_external_field, rebuild_external_field

    if operation in {"import", "hirshfeld_import"}:
        layer = read_external_field(payload["path"], source, settings=payload.get("settings"), options=options)
        if operation == "hirshfeld_import":
            from molecule_editor.crystal.hirshfeld import analyze_hirshfeld

            return analyze_hirshfeld(layer, source, payload["selection"], options=options)
        return layer
    if operation == "regenerate":
        previous = payload["layer"]
        generic = {key: value for key, value in previous.items() if key != "hirshfeld"}
        settings = dict(payload.get("settings") or {})
        analysis = previous.get("hirshfeld") or {}
        display_range = analysis.get("display_range")
        if analysis.get("status") == "verified":
            from molecule_editor.crystal.hirshfeld import DEFAULT_D_NORM_RANGE

            range_value = settings.pop("scalar_range", display_range)
            display_range = list(DEFAULT_D_NORM_RANGE) if range_value is None else range_value
            settings.pop("color_mode", None)
        layer = rebuild_external_field(generic, source, settings=settings, options=options)
        if "hirshfeld" not in previous:
            return layer
        from molecule_editor.crystal.hirshfeld import analyze_hirshfeld, validate_hirshfeld

        if layer["transform"] != previous["transform"] or layer["declared_target"] != previous["declared_target"]:
            layer = analyze_hirshfeld(layer, source, payload.get("selection", ()), options=options)
        else:
            layer["hirshfeld"] = dict(analysis)
        if layer["hirshfeld"]["status"] == "verified":
            if display_range is not None:
                layer["hirshfeld"]["display_range"] = display_range
            validate_hirshfeld(layer["hirshfeld"], layer["surface"], layer=layer)
        return layer
    if operation == "inspect":
        return payload["layer"]
    raise ValueError("未対応の外部場操作です。")


class _Task(QtCore.QRunnable):
    def __init__(self, request: _Request, compute: Callable):
        super().__init__()
        self.request = request
        self.compute = compute
        self.signals = _Signals()

    @QtCore.Slot()
    def run(self):
        request = self.request
        last = ["", 0.0]

        def progress(*, phase, current=0, total=0, **_):
            request.token.throw_if_cancelled(phase=phase)
            now = time.monotonic()
            if phase == last[0] and current < total and now - last[1] < 0.05:
                return
            last[:] = [phase, now]
            self.signals.progress.emit(request.request_id, current, total, phase)

        layer, error, cancelled = None, "", False
        issues = ()
        options = DocumentLoadOptions(parser_cancel_token=request.token, parser_progress_callback=progress)
        try:
            request.token.throw_if_cancelled(phase="external_field_start")
            layer = self.compute(request.source, request.operation, request.payload, options)
            if self.compute is _compute:
                from molecule_editor.crystal.external_field import external_field_issues

                issues = tuple(external_field_issues(layer, request.source))
            request.token.throw_if_cancelled(phase="external_field_done")
        except ParserCancelledError:
            cancelled = True
        except Exception as exc:
            error = str(exc)
        self.signals.finished.emit(ExternalFieldResult(request.request_id, request.molecule, layer, error, cancelled,
                                                     issues=issues, signature=request.signature,
                                                     selection=request.payload.get("selection"), operation=request.operation))


class ExternalFieldController(QtCore.QObject):
    resultReady = QtCore.Signal(object)
    progressChanged = QtCore.Signal(int, int, int, str)
    started = QtCore.Signal(int)
    idle = QtCore.Signal()

    def __init__(self, parent=None, *, compute=None, is_current=None, selected_atoms=None):
        super().__init__(parent)
        self._compute = compute or _compute
        self._is_current = is_current or (lambda _: True)
        self._selected_atoms = selected_atoms or (lambda: ())
        self._pool = QtCore.QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._generation = 0
        self._active = None
        self._pending = None
        self._task = None
        self._closed = False

    def is_running(self):
        return self._active is not None or self._pending is not None

    def is_result_current(self, result):
        return (not self._closed and result.request_id == self._generation and self._is_current(result.molecule)
                and result.signature == _signature(result.molecule)
                and (result.selection is None or result.selection == tuple(sorted(self._selected_atoms()))))

    def request(self, molecule: Molecule, operation: str, payload: dict) -> int:
        if self._closed:
            raise RuntimeError("外部場の処理は終了しています。")
        crystal = molecule.metadata.get("crystal_structure")
        if crystal is None:
            raise ValueError("外部場を重ねる結晶構造を選択してください。")
        metadata = {
            "crystal_structure": _snapshot_crystal(crystal),
            "crystal_instances": deepcopy(molecule.metadata.get("crystal_instances") or []),
            "crystal_unit_cell": deepcopy(molecule.metadata.get("crystal_unit_cell") or {}),
        }
        source = Molecule(molecule.name, molecule.path, [Atom(a.symbol, a.x, a.y, a.z, a.charge) for a in molecule.atoms],
                          [Bond(b.i, b.j, b.order, provenance=b.provenance) for b in molecule.bonds],
                          source_format=molecule.source_format, read_only=molecule.read_only, metadata=metadata)
        self._generation += 1
        request = _Request(self._generation, molecule, _signature(molecule), source, str(operation), deepcopy(payload), ParserCancellationToken())
        if self._active is None:
            self._start(request)
        else:
            self._active.token.cancel()
            self._pending = request
        return request.request_id

    def _start(self, request):
        task = _Task(request, self._compute)
        task.signals.progress.connect(self._progress, QtCore.Qt.QueuedConnection)
        task.signals.finished.connect(self._finished, QtCore.Qt.QueuedConnection)
        self._active, self._task = request, task
        self.started.emit(request.request_id)
        self._pool.start(task)

    @QtCore.Slot(int, int, int, str)
    def _progress(self, request_id, current, total, phase):
        if not self._closed and request_id == self._generation:
            self.progressChanged.emit(request_id, current, total, phase)

    @QtCore.Slot(object)
    def _finished(self, result):
        request = self._active
        if request is None or request.request_id != result.request_id:
            return
        stale = not self.is_result_current(result)
        pending, self._pending = self._pending, None
        self._active, self._task = None, None
        if not self._closed:
            self.resultReady.emit(replace(result, stale=stale, cancelled=result.cancelled or request.token.is_cancelled()))
        if pending is not None and not self._closed and pending.request_id == self._generation and self._active is None:
            self._start(pending)
        elif self._active is None:
            self.idle.emit()

    @QtCore.Slot()
    def cancel(self):
        self._generation += 1
        self._pending = None
        if self._active is not None:
            self._active.token.cancel()

    def shutdown(self):
        self._closed = True
        self.cancel()
        self._pool.clear()
