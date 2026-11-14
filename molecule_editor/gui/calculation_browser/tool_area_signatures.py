from __future__ import annotations

"""Signature helpers for calculation-browser tool view rebuild decisions.

The tool view has two different invalidation scopes:

* build signature: which sections and controls must exist.
* sync signature: which current object/state values should be pushed into the
  already-built controls.

Keeping these separate lets tree navigation update the active target without
rebuilding the full set of widgets when the tool schema is unchanged.
"""

from collections.abc import Mapping
from typing import Any

from PySide6 import QtWidgets

from molecule_editor.core.documents import DocumentKind, document_kind_for_molecule
from molecule_editor.core.models import Molecule
from molecule_editor.workflow import WorkflowState


def _metadata(mol: Molecule | None) -> Mapping[str, Any]:
    data = getattr(mol, "metadata", None)
    return data if isinstance(data, Mapping) else {}


def _safe_document_kind_name(mol: Molecule | None) -> str:
    if mol is None:
        return "none"
    try:
        kind = document_kind_for_molecule(mol)
    except Exception:
        return "unknown"
    return getattr(kind, "value", str(kind))


def _has_fchk_value(metadata: Mapping[str, Any], key: str) -> bool:
    fchk = metadata.get("fchk")
    return isinstance(fchk, Mapping) and bool(fchk.get(key))


def _job_type(metadata: Mapping[str, Any]) -> str:
    return str(metadata.get("job_type") or "")


def _bool_capabilities(item: QtWidgets.QTreeWidgetItem | None, mol: Molecule | None, state: WorkflowState, kind: str) -> tuple[tuple[str, bool], ...]:
    metadata = _metadata(mol)
    fchk = metadata.get("fchk") if isinstance(metadata.get("fchk"), Mapping) else {}
    frequency_payload = None
    td_payload = None
    if item is not None:
        try:
            from molecule_editor.gui.main_window_constants import FREQUENCY_ROLE, TD_STATE_ROLE

            frequency_payload = item.data(0, FREQUENCY_ROLE)
            td_payload = item.data(0, TD_STATE_ROLE)
        except Exception:
            frequency_payload = None
            td_payload = None
    source_format = str(getattr(mol, "source_format", "") or "").lower() if mol is not None else ""
    job_type = _job_type(metadata)
    flags: dict[str, bool] = {
        "has_molecule": mol is not None,
        "overlay": bool(metadata.get("overlay_layer_count") or metadata.get("overlay_layers")),
        "trajectory_multi": any(_int_gt(metadata.get(key), 1) for key in ("multi_structure_count", "frame_count", "trajectory_frame_count")),
        "calc_gaussian_kind": str(kind or "").startswith("gaussian"),
        "calc_optimization_like": job_type in {"構造最適化", "TD-DFT構造最適化", "IRC", "Scan"},
        "calc_optimization_step": str(kind or "") == "gaussian_step" and job_type in {"構造最適化", "TD-DFT構造最適化"},
        "calc_vibration": job_type == "振動数計算",
        "calc_td": job_type in {"TD-DFT", "TD-DFT構造最適化"},
        "has_frequency_payload": isinstance(frequency_payload, Mapping) and bool(frequency_payload),
        "has_td_payload": isinstance(td_payload, Mapping) and bool(td_payload),
        "has_frequencies": bool(metadata.get("frequencies")),
        "has_td_states": bool(metadata.get("td_states")),
        "has_nmr": bool(metadata.get("nmr_shieldings")),
        "has_mulliken_charges": bool(metadata.get("mulliken_charges") or metadata.get("charge_populations")),
        "has_fchk_charges": bool(
            isinstance(fchk, Mapping)
            and (
                fchk.get("atomic_charges")
                or fchk.get("charge_populations")
                or fchk.get("charge_populations_pending")
            )
        ),
        "has_fchk_orbitals": bool(isinstance(fchk, Mapping) and fchk.get("orbitals")),
        "has_orbital_preview": bool(metadata.get("orbital_analysis")) or _has_fchk_value(metadata, "orbitals"),
        "has_dipole": _has_dipole(metadata),
        "has_cube": bool(getattr(mol, "cube", None)),
        "input_source": state is WorkflowState.INPUT_SETUP or source_format == "gaussian_input",
        "crystal_source": state is WorkflowState.CRYSTAL_VIEWER or source_format == "cif",
    }
    return tuple(sorted(flags.items()))


def _has_dipole(metadata: Mapping[str, Any]) -> bool:
    moment = metadata.get("dipole_moment_debye")
    if not isinstance(moment, Mapping):
        fchk = metadata.get("fchk")
        if isinstance(fchk, Mapping):
            moment = fchk.get("dipole_moment_debye")
    return isinstance(moment, Mapping)


def _int_gt(value: Any, threshold: int) -> bool:
    try:
        return int(value or 0) > threshold
    except Exception:
        return False


def _schema_kind(kind: str) -> str:
    text = str(kind or "")
    if text.startswith("gaussian_step"):
        return "gaussian_step"
    if text.startswith("gaussian"):
        return "gaussian"
    if text.startswith("cif"):
        return "cif"
    if text.startswith("fchk"):
        return "fchk"
    if text.startswith("cube"):
        return "cube"
    return text


def tool_area_build_signature(item: QtWidgets.QTreeWidgetItem | None, mol: Molecule | None, state: WorkflowState, kind: str) -> tuple[Any, ...]:
    metadata = _metadata(mol)
    return (
        "build.v1",
        state.value,
        _schema_kind(kind),
        _safe_document_kind_name(mol),
        str(getattr(mol, "source_format", "") or "").lower() if mol is not None else "",
        _job_type(metadata),
        _bool_capabilities(item, mol, state, kind),
    )


def tool_area_sync_signature(item: QtWidgets.QTreeWidgetItem | None, mol: Molecule | None, state: WorkflowState, kind: str) -> tuple[Any, ...]:
    metadata = _metadata(mol)
    return (
        "sync.v1",
        state.value,
        str(kind or ""),
        id(item),
        id(mol),
        len(metadata),
        metadata.get("settings_version"),
        metadata.get("visual_settings_version"),
        metadata.get("crystal_overlay_settings_version"),
        getattr(mol, "modified", False) if mol is not None else False,
    )
