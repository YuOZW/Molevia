from __future__ import annotations

"""Asynchronous molecular-orbital scalar-grid computation.

Only detached volume-data generation runs on the worker.  Renderer, mapper and
actor mutation remains in the GUI thread.  A private one-thread pool keeps the
number of simultaneous heavy GTO jobs bounded; later native/OpenMP stages can
therefore use CPU parallelism without multiplying foreground workers.
"""

from dataclasses import dataclass
import time
from typing import Any, Callable, Mapping

from PySide6 import QtCore

from molecule_editor.core.models import Atom, Bond, CubeData, Molecule
from molecule_editor.core.mo_grid_cache import MoGridCache, MoGridCacheKey, build_mo_grid_cache_key, normalize_mo_grid_options
from molecule_editor.core.performance import perf_event, perf_span

MoCubeCompute = Callable[[Molecule, dict[str, Any], dict[str, Any]], CubeData]


@dataclass(frozen=True)
class MoComputeSubmission:
    request_id: int
    cache_key: MoGridCacheKey
    cache_hit: bool = False
    cube: CubeData | None = None
    started: bool = False
    queued: bool = False
    deduplicated: bool = False
    replaced_request_id: int | None = None


@dataclass(frozen=True)
class MoComputeResult:
    request_id: int
    cache_key: MoGridCacheKey
    molecule_id: int
    cube: CubeData | None = None
    error: str = ""
    stale: bool = False
    elapsed_seconds: float = 0.0
    purpose: str = "foreground"


@dataclass(frozen=True)
class MoPrefetchSubmission:
    request_id: int
    cache_key: MoGridCacheKey
    cache_hit: bool = False
    started: bool = False
    deferred: bool = False
    deduplicated: bool = False


@dataclass(frozen=True)
class _MoComputeRequest:
    request_id: int
    cache_key: MoGridCacheKey
    molecule: Molecule
    compute_molecule: Molecule
    orbital: dict[str, Any]
    grid_options: dict[str, Any]
    purpose: str = "foreground"
    prefetch_generation: int = 0


class _MoWorkerSignals(QtCore.QObject):
    finished = QtCore.Signal(object)


class _MoComputeTask(QtCore.QRunnable):
    def __init__(self, request: _MoComputeRequest, compute: MoCubeCompute) -> None:
        super().__init__()
        self.request = request
        self.compute = compute
        self.signals = _MoWorkerSignals()

    @QtCore.Slot()
    def run(self) -> None:
        started = time.perf_counter()
        cube: CubeData | None = None
        error = ""
        try:
            with perf_span(
                "mo.grid_generate",
                request_id=self.request.request_id,
                mo_index=self.request.cache_key.orbital_index,
                spin=self.request.cache_key.spin,
            ):
                cube = self.compute(self.request.compute_molecule, self.request.orbital, self.request.grid_options)
        except Exception as exc:  # defensive worker boundary
            error = f"{type(exc).__name__}: {exc}"
        self.signals.finished.emit(
            MoComputeResult(
                request_id=self.request.request_id,
                cache_key=self.request.cache_key,
                molecule_id=id(self.request.molecule),
                cube=cube,
                error=error,
                elapsed_seconds=max(0.0, time.perf_counter() - started),
                purpose=self.request.purpose,
            )
        )



def _snapshot_molecule_for_worker(mol: Molecule) -> Molecule:
    """Freeze geometry/top-level metadata used by a background MO request."""

    metadata = dict(getattr(mol, "metadata", {}) or {})
    fchk = metadata.get("fchk")
    if isinstance(fchk, dict):
        metadata["fchk"] = dict(fchk)
    return Molecule(
        name=mol.name,
        path=mol.path,
        atoms=[Atom(atom.symbol, atom.x, atom.y, atom.z, atom.charge) for atom in mol.atoms],
        bonds=[Bond(bond.i, bond.j, bond.order) for bond in mol.bonds],
        cube=None,
        source_format=mol.source_format,
        comment=mol.comment,
        read_only=mol.read_only,
        metadata=metadata,
        modified=mol.modified,
    )

def _default_compute(mol: Molecule, orbital: dict[str, Any], grid_options: dict[str, Any]) -> CubeData:
    # ``make_fchk_orbital_preview_cube`` constructs detached vtkImageData and
    # optional vtkImageResample output only; it does not access a renderer,
    # mapper, actor, render window or Qt widget.  The resulting CubeData is
    # committed to the rendering pipeline later on the GUI thread.
    from molecule_editor.core.fchk import make_fchk_orbital_preview_cube

    return make_fchk_orbital_preview_cube(mol, orbital, **grid_options)


class MoComputeController(QtCore.QObject):
    """Cache-first, single-heavy-worker controller for MO grid requests."""

    resultReady = QtCore.Signal(object)  # foreground MoComputeResult
    prefetchFinished = QtCore.Signal(object)  # background MoComputeResult
    requestStarted = QtCore.Signal(int)
    prefetchStarted = QtCore.Signal(int)

    def __init__(
        self,
        parent: QtCore.QObject | None = None,
        *,
        cache: MoGridCache | None = None,
        compute: MoCubeCompute | None = None,
    ) -> None:
        super().__init__(parent)
        self.cache = cache or MoGridCache(max_entries=12)
        self._compute = compute or _default_compute
        self._pool = QtCore.QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._sequence = 0
        self._latest_request_id = 0
        self._active_request: _MoComputeRequest | None = None
        self._active_task: _MoComputeTask | None = None
        self._pending_request: _MoComputeRequest | None = None
        self._prefetch_generation = 0
        self._closed = False

    def is_running(self) -> bool:
        return self._active_request is not None

    def is_prefetch_running(self) -> bool:
        return self._active_request is not None and self._active_request.purpose == "prefetch"

    @property
    def active_request_id(self) -> int | None:
        return None if self._active_request is None else self._active_request.request_id

    @property
    def pending_request_id(self) -> int | None:
        return None if self._pending_request is None else self._pending_request.request_id

    def request(
        self,
        mol: Molecule,
        orbital: Mapping[str, Any],
        grid_options: Mapping[str, Any] | None = None,
    ) -> MoComputeSubmission:
        if self._closed:
            raise RuntimeError("MO compute controller is closed")

        options = normalize_mo_grid_options(grid_options)
        orbital_dict = dict(orbital)
        key = build_mo_grid_cache_key(mol, orbital_dict, options)
        with perf_span("mo.cache_lookup", mo_index=key.orbital_index, spin=key.spin):
            cube = self.cache.get(key)
        if cube is not None:
            perf_event("mo.cache_hit", mo_index=key.orbital_index, spin=key.spin)
            return MoComputeSubmission(request_id=0, cache_key=key, cache_hit=True, cube=cube)
        perf_event("mo.cache_miss", mo_index=key.orbital_index, spin=key.spin)

        active = self._active_request
        if active is not None and active.purpose == "foreground" and active.cache_key == key:
            replaced = None if self._pending_request is None else self._pending_request.request_id
            self._pending_request = None
            self._latest_request_id = active.request_id
            return MoComputeSubmission(
                request_id=active.request_id,
                cache_key=key,
                deduplicated=True,
                started=True,
                replaced_request_id=replaced,
            )

        pending = self._pending_request
        if pending is not None and pending.cache_key == key:
            self._latest_request_id = pending.request_id
            return MoComputeSubmission(
                request_id=pending.request_id,
                cache_key=key,
                deduplicated=True,
                queued=True,
            )

        self._sequence += 1
        request = _MoComputeRequest(
            request_id=self._sequence,
            cache_key=key,
            molecule=mol,
            compute_molecule=_snapshot_molecule_for_worker(mol),
            orbital=orbital_dict,
            grid_options=options,
            purpose="foreground",
        )
        self._latest_request_id = request.request_id

        if active is None:
            self._start(request, priority=1)
            return MoComputeSubmission(request_id=request.request_id, cache_key=key, started=True)

        replaced = None if pending is None else pending.request_id
        self._pending_request = request
        return MoComputeSubmission(
            request_id=request.request_id,
            cache_key=key,
            queued=True,
            replaced_request_id=replaced,
        )

    def prefetch(
        self,
        mol: Molecule,
        orbital: Mapping[str, Any],
        grid_options: Mapping[str, Any] | None = None,
    ) -> MoPrefetchSubmission:
        """Start one low-priority cache-only MO request when the worker is idle.

        Prefetch never creates an additional heavy worker.  If foreground work is
        active or queued, the caller receives ``deferred=True`` and should retry
        after a later idle interval.
        """

        if self._closed:
            raise RuntimeError("MO compute controller is closed")
        options = normalize_mo_grid_options(grid_options)
        orbital_dict = dict(orbital)
        key = build_mo_grid_cache_key(mol, orbital_dict, options)
        cube = self.cache.get(key)
        if cube is not None:
            perf_event("mo.prefetch_cache_hit", mo_index=key.orbital_index, spin=key.spin)
            return MoPrefetchSubmission(request_id=0, cache_key=key, cache_hit=True)

        active = self._active_request
        if active is not None:
            if active.cache_key == key:
                return MoPrefetchSubmission(
                    request_id=active.request_id, cache_key=key, deferred=True, deduplicated=True
                )
            return MoPrefetchSubmission(request_id=0, cache_key=key, deferred=True)
        if self._pending_request is not None:
            return MoPrefetchSubmission(request_id=0, cache_key=key, deferred=True)

        self._sequence += 1
        request = _MoComputeRequest(
            request_id=self._sequence,
            cache_key=key,
            molecule=mol,
            compute_molecule=_snapshot_molecule_for_worker(mol),
            orbital=orbital_dict,
            grid_options=options,
            purpose="prefetch",
            prefetch_generation=self._prefetch_generation,
        )
        self._start(request, priority=-1)
        perf_event("mo.prefetch_start", request_id=request.request_id, mo_index=key.orbital_index, spin=key.spin)
        return MoPrefetchSubmission(request_id=request.request_id, cache_key=key, started=True)

    def cancel_prefetch(self) -> None:
        """Invalidate cache-only work without attempting unsafe hard cancellation."""

        self._prefetch_generation += 1

    def invalidate(self) -> None:
        """Invalidate current/pending UI intent without blocking an active kernel."""

        self._sequence += 1
        self._latest_request_id = self._sequence
        self._pending_request = None
        self.cancel_prefetch()

    def shutdown(self) -> None:
        self._closed = True
        self.invalidate()
        self._pool.clear()

    def _start(self, request: _MoComputeRequest, *, priority: int = 0) -> None:
        if self._closed:
            return
        task = _MoComputeTask(request, self._compute)
        task.signals.finished.connect(self._on_task_finished, QtCore.Qt.ConnectionType.QueuedConnection)
        self._active_request = request
        self._active_task = task
        if request.purpose == "prefetch":
            self.prefetchStarted.emit(request.request_id)
        else:
            self.requestStarted.emit(request.request_id)
        self._pool.start(task, priority)

    @QtCore.Slot(object)
    def _on_task_finished(self, raw_result: object) -> None:
        if not isinstance(raw_result, MoComputeResult):
            return
        request = self._active_request
        if request is None or request.request_id != raw_result.request_id:
            return

        self._active_request = None
        self._active_task = None
        if request.purpose == "prefetch":
            stale = request.prefetch_generation != self._prefetch_generation
        else:
            stale = raw_result.request_id != self._latest_request_id

        if not stale:
            # Geometry/source/basis revisions may change while a worker is running.
            try:
                current_key = build_mo_grid_cache_key(request.molecule, request.orbital, request.grid_options)
            except Exception:
                current_key = None
            stale = current_key != request.cache_key

        result = MoComputeResult(
            request_id=raw_result.request_id,
            cache_key=raw_result.cache_key,
            molecule_id=raw_result.molecule_id,
            cube=raw_result.cube,
            error=raw_result.error,
            stale=stale,
            elapsed_seconds=raw_result.elapsed_seconds,
            purpose=request.purpose,
        )
        if not stale and not result.error and result.cube is not None:
            self.cache.put(result.cache_key, result.cube)

        if not self._closed:
            if request.purpose == "prefetch":
                perf_event(
                    "mo.prefetch_done",
                    request_id=result.request_id,
                    mo_index=result.cache_key.orbital_index,
                    spin=result.cache_key.spin,
                    stale=result.stale,
                    elapsed_seconds=result.elapsed_seconds,
                )
                self.prefetchFinished.emit(result)
            else:
                self.resultReady.emit(result)

        pending = self._pending_request
        self._pending_request = None
        if self._closed or pending is None or pending.request_id != self._latest_request_id:
            return

        # A foreground request may have arrived while a matching prefetch was
        # finishing.  Serve it directly from the newly populated cache rather
        # than launching the same expensive grid computation again.
        cached = self.cache.get(pending.cache_key)
        if cached is not None:
            if not self._closed:
                self.resultReady.emit(
                    MoComputeResult(
                        request_id=pending.request_id,
                        cache_key=pending.cache_key,
                        molecule_id=id(pending.molecule),
                        cube=cached,
                        purpose="foreground",
                    )
                )
            return
        self._start(pending, priority=1)
