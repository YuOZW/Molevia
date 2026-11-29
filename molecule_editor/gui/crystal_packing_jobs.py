"""Cancelable crystal expansion with GUI-thread commit and request identity."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, replace
import json
import time
from typing import Callable

from PySide6 import QtCore, QtWidgets

from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.parser_progress import ParserCancellationToken, ParserCancelledError
from molecule_editor.crystal.models import CrystalStructure


def _scene_signature(molecule: Molecule) -> tuple:
    metadata = molecule.metadata
    crystal = metadata.get("crystal_structure")
    source = None
    if isinstance(crystal, CrystalStructure):
        source = (
            crystal.cell.frac_to_cart.tobytes(),
            tuple((site.label, site.element, site.frac.tobytes(), site.occupancy,
                   site.disorder_assembly, site.disorder_group) for site in crystal.sites_asym),
            tuple((op.rotation.tobytes(), op.translation.tobytes()) for op in crystal.symmetry_ops),
            tuple((bond.label1, bond.label2, bond.distance, bond.site_symmetry_1, bond.site_symmetry_2) for bond in crystal.geom_bonds),
        )
    settings = {key: metadata.get(key) for key in (
        "crystal_display_mode", "crystal_cell_ranges", "crystal_fractional_bounds",
        "crystal_packing_inclusion", "crystal_figure_state", "structure_revision",
        "geometry_revision", "edit_revision", "structure_settings", "crystal_instances",
        "crystal_component_ids", "crystal_view_axis", "crystal_view_axis_plan", "camera_projection_mode",
    )}
    return (
        id(crystal), source,
        tuple((atom.symbol, atom.x, atom.y, atom.z, atom.charge) for atom in molecule.atoms),
        tuple((bond.i, bond.j, bond.order) for bond in molecule.bonds),
        json.dumps(settings, sort_keys=True, default=str),
    )


def _snapshot_crystal(crystal: CrystalStructure) -> CrystalStructure:
    # Display caches contain expanded Molecules and must stay with their owner.
    metadata = {key: value for key, value in crystal.metadata.items() if not str(key).startswith("_")}
    return deepcopy(replace(crystal, metadata=metadata))


@dataclass(frozen=True)
class CrystalPackingResult:
    request_id: int
    molecule: Molecule
    packing: Molecule | None = None
    error: str = ""
    cancelled: bool = False
    stale: bool = False
    reset_camera: bool = True
    analyzed_contacts: tuple[frozenset[str], list[dict], list[dict]] | None = None
    contact_criteria: dict | None = None


@dataclass(frozen=True)
class _PackingRequest:
    request_id: int
    molecule: Molecule
    signature: tuple
    crystal: CrystalStructure
    bounds: tuple[tuple[float, float], ...]
    inclusion: str
    color_by_molecule: bool
    token: ParserCancellationToken
    source: Molecule | None = None
    selected: tuple[int, ...] = ()
    radius: float = 5.0
    generations: int | None = None
    interaction_types: frozenset[str] | None = None
    fit_camera: bool = True
    contact_analysis: str | None = None


class _PackingSignals(QtCore.QObject):
    progress = QtCore.Signal(int, int, int, str)
    finished = QtCore.Signal(object)


def _build_packing(crystal, bounds, *, inclusion, color_by_molecule, options):
    from molecule_editor.crystal.packing_workflow import build_fractional_packing_molecule

    return build_fractional_packing_molecule(
        crystal, bounds, inclusion=inclusion, color_by_molecule=color_by_molecule, options=options,
    )


def _build_environment(source, selected, *, radius, generations, interaction_types, color_by_molecule, options):
    from molecule_editor.crystal.packing import build_interaction_grown_environment, build_selected_molecular_environment

    if generations is None:
        return build_selected_molecular_environment(
            source, selected, radius=radius, color_by_molecule=color_by_molecule, options=options,
        )
    return build_interaction_grown_environment(
        source, selected, radius=radius, generations=generations, interaction_types=interaction_types,
        color_by_molecule=color_by_molecule, options=options,
    )


class _PackingTask(QtCore.QRunnable):
    def __init__(self, request: _PackingRequest, compute: Callable, environment_compute: Callable) -> None:
        super().__init__()
        self.request = request
        self.compute = compute
        self.environment_compute = environment_compute
        self.signals = _PackingSignals()

    @QtCore.Slot()
    def run(self) -> None:
        request = self.request
        last_progress = ["", 0.0]

        def progress(*, phase, current=0, total=0, **_metadata):
            request.token.throw_if_cancelled(phase=phase)
            now = time.monotonic()
            if phase == last_progress[0] and current < total and now - last_progress[1] < 0.05:
                return
            last_progress[:] = [phase, now]
            self.signals.progress.emit(request.request_id, current, total, phase)

        options = DocumentLoadOptions(parser_cancel_token=request.token, parser_progress_callback=progress)
        packing, error, cancelled = None, "", False
        analyzed_contacts = None
        contact_criteria = None
        try:
            request.token.throw_if_cancelled(phase="packing_start")
            if request.source is None:
                packing = self.compute(
                    request.crystal, request.bounds, inclusion=request.inclusion,
                    color_by_molecule=request.color_by_molecule, options=options,
                )
            elif request.contact_analysis != "current":
                packing = self.environment_compute(
                    request.source, request.selected, radius=request.radius, generations=request.generations,
                    interaction_types=request.interaction_types, color_by_molecule=request.color_by_molecule, options=options,
                )
            if request.contact_analysis:
                from molecule_editor.crystal.figure_state import analyze_crystal_figure_contacts

                target = request.source if request.contact_analysis == "current" else packing
                kinds = request.interaction_types or frozenset()
                contact_criteria = (request.source.metadata.get("crystal_figure_state") or {}).get("contact_criteria") or {}
                target.metadata["crystal_figure_state"] = {"contact_criteria": contact_criteria}
                rows = analyze_crystal_figure_contacts(target, kinds, options=options)
                analyzed_contacts = (kinds, rows, list(target.metadata.get("crystal_unresolved_reported_contacts") or ()))
            request.token.throw_if_cancelled(phase="packing_complete")
        except ParserCancelledError:
            cancelled = True
        except Exception as exc:
            error = str(exc)
        self.signals.finished.emit(CrystalPackingResult(
            request.request_id, request.molecule, packing, error, cancelled, reset_camera=request.fit_camera,
            analyzed_contacts=analyzed_contacts,
            contact_criteria=contact_criteria,
        ))


class CrystalPackingController(QtCore.QObject):
    resultReady = QtCore.Signal(object)
    progressChanged = QtCore.Signal(int, int, int, str)
    started = QtCore.Signal(int)
    idle = QtCore.Signal()

    def __init__(self, parent=None, *, compute: Callable | None = None, environment_compute: Callable | None = None,
                 is_current: Callable[[Molecule], bool] | None = None):
        super().__init__(parent)
        self._pool = QtCore.QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._compute = compute or _build_packing
        self._environment_compute = environment_compute or _build_environment
        self._is_current = is_current or (lambda _molecule: True)
        self._generation = 0
        self._active: _PackingRequest | None = None
        self._task: _PackingTask | None = None
        self._pending: _PackingRequest | None = None
        self._closed = False

    def is_running(self) -> bool:
        return self._active is not None or self._pending is not None

    def request(self, molecule: Molecule, bounds, inclusion: str = "centroid") -> int:
        if self._closed:
            raise RuntimeError("The crystal packing controller is closed.")
        crystal = molecule.metadata.get("crystal_structure")
        if not isinstance(crystal, CrystalStructure):
            raise ValueError("分率座標パッキングには結晶構造が必要です。")
        self._generation += 1
        request = _PackingRequest(
            self._generation, molecule, _scene_signature(molecule), _snapshot_crystal(crystal),
            tuple(tuple(float(value) for value in pair) for pair in bounds), str(inclusion),
            bool(molecule.metadata.get("crystal_color_by_molecule")), ParserCancellationToken(),
        )
        return self._submit(request)

    def request_environment(self, molecule: Molecule, selected, *, radius: float,
                            generations: int | None = None, interaction_types=None, fit_camera: bool = False,
                            contact_analysis: str | None = None, contact_criteria: dict | None = None) -> int:
        if self._closed:
            raise RuntimeError("The crystal packing controller is closed.")
        crystal = molecule.metadata.get("crystal_structure")
        if not isinstance(crystal, CrystalStructure):
            raise ValueError("近傍表示には結晶構造が必要です。")
        self._generation += 1
        detached_crystal = _snapshot_crystal(crystal)
        if contact_criteria is None:
            contact_criteria = (molecule.metadata.get("crystal_figure_state") or {}).get("contact_criteria")
        source = Molecule(
            molecule.name, molecule.path,
            [Atom(atom.symbol, atom.x, atom.y, atom.z, atom.charge) for atom in molecule.atoms],
            bonds=[Bond(bond.i, bond.j, bond.order, provenance=bond.provenance) for bond in molecule.bonds],
            source_format=molecule.source_format, read_only=molecule.read_only,
            metadata={
                "crystal_structure": detached_crystal,
                "crystal_instances": deepcopy(molecule.metadata.get("crystal_instances") or []),
                "crystal_component_ids": list(molecule.metadata.get("crystal_component_ids") or []),
                "crystal_figure_state": {"contact_criteria": deepcopy(contact_criteria)},
            },
        )
        request = _PackingRequest(
            self._generation, molecule, _scene_signature(molecule), detached_crystal, (), "",
            bool(molecule.metadata.get("crystal_color_by_molecule")), ParserCancellationToken(),
            source=source, selected=tuple(int(index) for index in selected), radius=float(radius),
            generations=None if generations is None else int(generations),
            interaction_types=None if interaction_types is None else frozenset(str(kind) for kind in interaction_types),
            fit_camera=fit_camera,
            contact_analysis=contact_analysis,
        )
        return self._submit(request)

    def _submit(self, request: _PackingRequest) -> int:
        if self._active is None:
            self._start(request)
        else:
            self._active.token.cancel()
            self._pending = request
        return request.request_id

    def _start(self, request: _PackingRequest) -> None:
        task = _PackingTask(request, self._compute, self._environment_compute)
        task.signals.progress.connect(self._progress, QtCore.Qt.ConnectionType.QueuedConnection)
        task.signals.finished.connect(self._finished, QtCore.Qt.ConnectionType.QueuedConnection)
        self._active, self._task = request, task
        self.started.emit(request.request_id)
        self._pool.start(task)

    @QtCore.Slot(int, int, int, str)
    def _progress(self, request_id: int, current: int, total: int, phase: str) -> None:
        if not self._closed and request_id == self._generation:
            self.progressChanged.emit(request_id, current, total, phase)

    @QtCore.Slot(object)
    def _finished(self, result: CrystalPackingResult) -> None:
        request = self._active
        if request is None or request.request_id != result.request_id:
            return
        stale = (self._closed or result.request_id != self._generation
                 or not self._is_current(request.molecule)
                 or request.signature != _scene_signature(request.molecule))
        self._active, self._task = None, None
        if not self._closed:
            self.resultReady.emit(replace(result, stale=stale, cancelled=result.cancelled or request.token.is_cancelled()))
        pending, self._pending = self._pending, None
        if pending is not None and not self._closed:
            self._start(pending)
        else:
            self.idle.emit()

    @QtCore.Slot()
    def cancel(self) -> None:
        # The worker is executing a blocking numerical function, so a queued
        # QObject slot cannot deliver cancellation to it. The token is thread-safe.
        self._generation += 1
        self._pending = None
        if self._active is not None:
            self._active.token.cancel()

    def shutdown(self) -> None:
        self._closed = True
        self.cancel()
        self._pool.clear()


class _PackingWindowBridge(QtCore.QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.controller = CrystalPackingController(self, is_current=self._is_current)
        self._commit_callback: tuple[int, Callable] | None = None
        self._request_camera: tuple[int, object] | None = None
        self.progress = QtWidgets.QProgressDialog("結晶パッキングを生成しています。", "キャンセル", 0, 0, window)
        self.progress.setWindowTitle("結晶パッキング")
        self.progress.setWindowModality(QtCore.Qt.WindowModality.NonModal)
        self.progress.setAutoClose(False)
        self.progress.setAutoReset(False)
        self.progress.setMinimumDuration(0)
        self.progress.hide()
        self.progress.canceled.connect(self.controller.cancel)
        self.controller.started.connect(self._started)
        self.controller.progressChanged.connect(self._progress)
        self.controller.resultReady.connect(self._result)
        self.controller.idle.connect(self.progress.hide)
        window.installEventFilter(self)

    def _is_current(self, molecule: Molecule) -> bool:
        return not getattr(self.window, "_is_closing", False) and self.window.view.molecule is molecule

    def eventFilter(self, watched, event) -> bool:
        if watched is self.window and event.type() == QtCore.QEvent.Type.Close:
            self.controller.shutdown()
            self.progress.hide()
        return super().eventFilter(watched, event)

    @QtCore.Slot(int)
    def _started(self, _request_id: int) -> None:
        self.progress.reset()
        self.progress.setRange(0, 0)
        self.progress.setLabelText("結晶パッキングを生成しています。")
        self.progress.show()

    @QtCore.Slot(int, int, int, str)
    def _progress(self, _request_id: int, current: int, total: int, phase: str) -> None:
        self.progress.setRange(0, total)
        self.progress.setValue(current)
        if phase == "crystal_contact_search":
            label = "結晶の接触を探索しています。"
        else:
            label = "化学結合を確認しています。" if phase.endswith("bonds") else "完全分子の配置を生成しています。"
        self.progress.setLabelText(label)

    @QtCore.Slot(object)
    def _result(self, result: CrystalPackingResult) -> None:
        callback = self._commit_callback
        if callback is not None and callback[0] == result.request_id:
            self._commit_callback = None
        if result.cancelled:
            self.window.statusBar().showMessage("結晶パッキングの生成をキャンセルしました。", 4000)
            return
        if result.stale:
            self.window.statusBar().showMessage("表示が変更されたため、前のパッキング結果を破棄しました。", 4000)
            return
        if result.error:
            from molecule_editor.gui.message_boxes import safe_warning

            safe_warning(self.window, "パッキング表示エラー", result.error)
            return
        from molecule_editor.crystal.packing import _copy_keep_metadata

        if result.packing is None:
            self._apply_contact_analysis(result)
            if callback is not None and callback[0] == result.request_id:
                callback[1](result.molecule)
            return
        source_crystal = result.molecule.metadata.get("crystal_structure")
        result_crystal = result.packing.metadata.get("crystal_structure")
        if isinstance(source_crystal, CrystalStructure) and isinstance(result_crystal, CrystalStructure):
            warning = result_crystal.metadata.get("packing_completion_warning")
            if warning:
                source_crystal.metadata["packing_completion_warning"] = warning
            else:
                source_crystal.metadata.pop("packing_completion_warning", None)
        reset_camera = result.reset_camera
        if self._request_camera is not None and self._request_camera[0] == result.request_id:
            reset_camera = reset_camera and self._request_camera[1] == self.window.view.camera_state()
        _copy_keep_metadata(result.molecule, result.packing)
        self._apply_contact_analysis(result)
        if callback is not None and callback[0] == result.request_id:
            callback[1](result.molecule)
        self.window._refresh_after_crystal_view_mutation(
            result.molecule, f"結晶構造の表示を更新しました。{len(result.molecule.atoms)} 原子", reset_camera=reset_camera,
        )

    @staticmethod
    def _apply_contact_analysis(result: CrystalPackingResult) -> None:
        if result.analyzed_contacts is None:
            return
        from molecule_editor.crystal.figure_state import cache_crystal_figure_contacts

        types, rows, unresolved = result.analyzed_contacts
        cache_crystal_figure_contacts(result.molecule, types, rows, criteria=result.contact_criteria)
        if "hbond" in types:
            result.molecule.metadata["crystal_unresolved_reported_contacts"] = unresolved


def start_crystal_packing_job(window, molecule: Molecule, bounds, inclusion: str = "centroid") -> int:
    bridge = _window_bridge(window)
    bridge._commit_callback = None
    request_id = bridge.controller.request(molecule, bounds, inclusion)
    bridge._request_camera = (request_id, window.view.camera_state())
    return request_id


def _window_bridge(window) -> _PackingWindowBridge:
    bridge = getattr(window, "_crystal_packing_jobs", None)
    if bridge is None:
        bridge = _PackingWindowBridge(window)
        window._crystal_packing_jobs = bridge
    return bridge


def start_crystal_environment_job(window, molecule: Molecule, selected, *, radius: float,
                                  generations: int | None = None, interaction_types=None, fit_camera: bool = False, on_commit=None) -> int:
    bridge = _window_bridge(window)
    request_id = bridge.controller.request_environment(
        molecule, selected, radius=radius, generations=generations, interaction_types=interaction_types, fit_camera=fit_camera,
        contact_analysis="result" if generations is not None and on_commit is not None else None,
    )
    bridge._commit_callback = (request_id, on_commit) if on_commit is not None else None
    bridge._request_camera = (request_id, window.view.camera_state())
    return request_id


def start_crystal_contact_analysis_job(window, molecule: Molecule, types, *, criteria=None, on_commit) -> int:
    bridge = _window_bridge(window)
    request_id = bridge.controller.request_environment(
        molecule, (), radius=0.0, interaction_types=types, contact_analysis="current", contact_criteria=criteria,
    )
    bridge._commit_callback = (request_id, on_commit)
    bridge._request_camera = None
    return request_id


def invalidate_crystal_packing_jobs(window) -> None:
    bridge = getattr(window, "_crystal_packing_jobs", None)
    if bridge is not None:
        bridge.controller.cancel()
