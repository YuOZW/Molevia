from __future__ import annotations

import time
import weakref
from dataclasses import dataclass
from typing import Any

from PySide6 import QtCore

from molecule_editor.core.bond_order_inference import (
    BOND_ORDER_INFERENCE_DETAILS_KEY,
    BOND_ORDER_INFERENCE_PENDING_KEY,
    BOND_ORDER_INFERENCE_SUMMARY_KEY,
    infer_bond_orders,
)
from molecule_editor.core.geometry_stats import geometry_revision
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.performance import perf_event
from molecule_editor.core.startup_trace import startup_mark, startup_span


@dataclass(frozen=True)
class BondOrderEnrichmentResult:
    molecule_id: int
    revision: int
    bond_count: int
    orders: tuple[int, ...]
    summary: dict[str, Any]
    details: tuple[dict[str, Any], ...]
    error: str = ""
    background_cpu_seconds: float = 0.0


class _WorkerSignals(QtCore.QObject):
    finished = QtCore.Signal(object)


class _BondOrderEnrichmentTask(QtCore.QRunnable):
    def __init__(self, mol: Molecule, revision: int, *, details_limit: int = 5_000) -> None:
        super().__init__()
        self._mol_ref = weakref.ref(mol)
        self._molecule_id = id(mol)
        self._revision = int(revision)
        self._details_limit = max(0, int(details_limit))
        self.signals = _WorkerSignals()

    @QtCore.Slot()
    def run(self) -> None:
        cpu_started = time.thread_time()
        mol = self._mol_ref()
        if mol is None:
            self.signals.finished.emit(
                BondOrderEnrichmentResult(
                    molecule_id=self._molecule_id,
                    revision=self._revision,
                    bond_count=0,
                    orders=(),
                    summary={},
                    details=(),
                    error="molecule_released",
                    background_cpu_seconds=max(0.0, time.thread_time() - cpu_started),
                )
            )
            return
        startup_mark(
            "background_enrichment_started",
            atom_count=len(mol.atoms),
            bond_count=len(mol.bonds),
            revision=self._revision,
        )
        try:
            with startup_span(
                "bond_order_enrichment.background",
                atom_count=len(mol.atoms),
                bond_count=len(mol.bonds),
            ):
                # Build the worker-owned snapshot off the GUI thread.  The live
                # molecule remains untouched until the revision guard succeeds.
                atoms = [Atom(a.symbol, a.x, a.y, a.z, a.charge) for a in mol.atoms]
                bonds = [Bond(b.i, b.j, b.order) for b in mol.bonds]
                temp = Molecule(
                    name=mol.name,
                    path=mol.path,
                    atoms=atoms,
                    bonds=bonds,
                    source_format=mol.source_format,
                    metadata={
                        "bond_connectivity_source": mol.metadata.get("bond_connectivity_source", "distance"),
                        "explicit_bond_orders": False,
                    },
                )
                report = infer_bond_orders(temp, apply=False)
                details: tuple[dict[str, Any], ...] = ()
                if len(report.candidates) <= self._details_limit:
                    details = tuple(candidate.to_metadata() for candidate in report.candidates)
                result = BondOrderEnrichmentResult(
                    molecule_id=self._molecule_id,
                    revision=self._revision,
                    bond_count=len(bonds),
                    orders=tuple(int(candidate.proposed_order) for candidate in report.candidates),
                    summary=report.summary_metadata(),
                    details=details,
                    background_cpu_seconds=max(0.0, time.thread_time() - cpu_started),
                )
        except Exception as exc:  # pragma: no cover - defensive worker boundary
            result = BondOrderEnrichmentResult(
                molecule_id=self._molecule_id,
                revision=self._revision,
                bond_count=0,
                orders=(),
                summary={},
                details=(),
                error=f"{type(exc).__name__}: {exc}",
                background_cpu_seconds=max(0.0, time.thread_time() - cpu_started),
            )
        self.signals.finished.emit(result)


class BondOrderEnrichmentManager(QtCore.QObject):
    def __init__(self, window: object) -> None:
        super().__init__(window if isinstance(window, QtCore.QObject) else None)
        self._window_ref = weakref.ref(window)
        self._active: dict[int, _BondOrderEnrichmentTask] = {}
        self._scheduled: set[int] = set()

    @property
    def active_count(self) -> int:
        return len(self._active)

    @property
    def scheduled_count(self) -> int:
        return len(self._scheduled)

    @property
    def is_idle(self) -> bool:
        return not self._active and not self._scheduled

    def _mark_discarded(self, reason: str, result: BondOrderEnrichmentResult) -> None:
        startup_mark(
            "background_enrichment_discarded",
            reason=str(reason),
            molecule_id=int(result.molecule_id),
            background_cpu_seconds=float(result.background_cpu_seconds),
        )
        perf_event("gui.bond_order_enrichment.result_discarded", reason=str(reason))

    def schedule_after_first_visual(self, mol: Molecule, *, delay_ms: int = 250) -> bool:
        metadata = getattr(mol, "metadata", None)
        if not isinstance(metadata, dict) or not bool(metadata.get(BOND_ORDER_INFERENCE_PENDING_KEY)):
            return False
        key = id(mol)
        if key in self._active or key in self._scheduled:
            return False
        self._scheduled.add(key)
        metadata["bond_order_inference_background_scheduled"] = True
        mol_ref = weakref.ref(mol)

        def begin() -> None:
            self._scheduled.discard(key)
            candidate = mol_ref()
            if candidate is None:
                startup_mark(
                    "background_enrichment_discarded",
                    reason="molecule_released_before_start",
                    molecule_id=int(key),
                    background_cpu_seconds=0.0,
                )
                return
            candidate_metadata = getattr(candidate, "metadata", None)
            if isinstance(candidate_metadata, dict):
                candidate_metadata.pop("bond_order_inference_background_scheduled", None)
            self.schedule(candidate)

        QtCore.QTimer.singleShot(max(0, int(delay_ms)), self, begin)
        startup_mark("bond_order_enrichment_deferred", delay_ms=max(0, int(delay_ms)))
        return True

    def schedule(self, mol: Molecule) -> bool:
        metadata = getattr(mol, "metadata", None)
        if not isinstance(metadata, dict) or not bool(metadata.get(BOND_ORDER_INFERENCE_PENDING_KEY)):
            return False
        key = id(mol)
        if key in self._active:
            return False
        revision = geometry_revision(mol)
        task = _BondOrderEnrichmentTask(mol, revision)
        task.signals.finished.connect(self._apply_result, QtCore.Qt.ConnectionType.QueuedConnection)
        self._active[key] = task
        metadata["bond_order_inference_background_active"] = True
        startup_mark("bond_order_enrichment_scheduled", atom_count=len(mol.atoms), bond_count=len(mol.bonds))
        QtCore.QThreadPool.globalInstance().start(task)
        return True

    @QtCore.Slot(object)
    def _apply_result(self, result: object) -> None:
        if not isinstance(result, BondOrderEnrichmentResult):
            return
        self._active.pop(result.molecule_id, None)
        window = self._window_ref()
        if window is None:
            self._mark_discarded("window_destroyed", result)
            return
        molecules = getattr(window, "molecules", ()) or ()
        mol = next((candidate for candidate in molecules if id(candidate) == result.molecule_id), None)
        if mol is None:
            self._mark_discarded("document_closed", result)
            return
        metadata = getattr(mol, "metadata", None)
        if not isinstance(metadata, dict):
            self._mark_discarded("invalid_metadata", result)
            return
        metadata.pop("bond_order_inference_background_active", None)
        if result.error:
            metadata["bond_order_inference_background_error"] = result.error
            self._mark_discarded("worker_error", result)
            return
        if geometry_revision(mol) != result.revision or len(mol.bonds) != result.bond_count:
            metadata["bond_order_inference_background_discarded"] = "geometry_revision_changed"
            self._mark_discarded("geometry_revision_changed", result)
            return
        if not bool(metadata.get(BOND_ORDER_INFERENCE_PENDING_KEY)):
            self._mark_discarded("no_longer_pending", result)
            return
        if len(result.orders) != len(mol.bonds):
            metadata["bond_order_inference_background_discarded"] = "bond_count_mismatch"
            self._mark_discarded("bond_count_mismatch", result)
            return
        for bond, order in zip(mol.bonds, result.orders):
            bond.order = int(order)
        summary = dict(result.summary)
        summary["applied"] = True
        summary["background"] = True
        metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY] = summary
        if result.details:
            metadata[BOND_ORDER_INFERENCE_DETAILS_KEY] = list(result.details)
        else:
            metadata.pop(BOND_ORDER_INFERENCE_DETAILS_KEY, None)
            metadata["bond_order_inference_details_omitted"] = True
        metadata[BOND_ORDER_INFERENCE_PENDING_KEY] = False
        metadata["bond_order_inference_background_done"] = True
        from molecule_editor.core.frame_topology import propagate_shared_topology_bond_orders

        propagated = propagate_shared_topology_bond_orders(molecules, mol, result.orders, summary=summary)
        if propagated:
            metadata["bond_order_inference_shared_frame_count"] = int(propagated)
        view = getattr(window, "view", None)
        if (
            bool(metadata.get("_molevia_large_scene_full_quality"))
            and getattr(view, "molecule", None) is mol
            and callable(getattr(view, "refresh_scene", None))
        ):
            view.refresh_scene(reset_camera=False)
        startup_mark(
            "background_enrichment_done",
            atom_count=len(mol.atoms),
            bond_count=len(mol.bonds),
            changed_count=int(summary.get("changed_count", 0)),
            background_cpu_seconds=float(result.background_cpu_seconds),
        )
        perf_event("gui.bond_order_enrichment.applied", changed_count=int(summary.get("changed_count", 0)))


def schedule_pending_bond_order_enrichment(window: object, mol: Molecule) -> bool:
    manager = getattr(window, "_bond_order_enrichment_manager", None)
    if not isinstance(manager, BondOrderEnrichmentManager):
        manager = BondOrderEnrichmentManager(window)
        setattr(window, "_bond_order_enrichment_manager", manager)
    return manager.schedule_after_first_visual(mol)


__all__ = [
    "BondOrderEnrichmentManager",
    "BondOrderEnrichmentResult",
    "schedule_pending_bond_order_enrichment",
]
