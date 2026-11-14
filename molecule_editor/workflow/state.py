from __future__ import annotations

"""Workflow-state classification for Molevia's UI state machine.

The document/editability layer in :mod:`molecule_editor.core.documents` answers
whether a loaded object is editable.  This module adds the next UX layer: which
high-level workspace should be presented for the selected object.
"""

from enum import Enum
from pathlib import Path
from typing import Mapping, Optional

from molecule_editor.core.documents import (
    DOCUMENT_READ_ONLY_REASON_KEY,
    DOCUMENT_SOURCE_PATH_KEY,
    DocumentKind,
    document_kind_for_molecule,
)
from molecule_editor.core.models import Molecule


class WorkflowState(str, Enum):
    """Top-level user workflow selected by the active document/molecule."""

    EMPTY = "EMPTY"
    BUILDER = "BUILDER"
    INPUT_SETUP = "INPUT_SETUP"
    RESULT_VIEWER = "RESULT_VIEWER"
    CRYSTAL_VIEWER = "CRYSTAL_VIEWER"
    TRAJECTORY_VIEWER = "TRAJECTORY_VIEWER"


_WORKFLOW_STATUS_LABELS: Mapping[WorkflowState, str] = {
    WorkflowState.EMPTY: "Workflow: EMPTY",
    WorkflowState.BUILDER: "Workflow: BUILDER",
    WorkflowState.INPUT_SETUP: "Workflow: INPUT_SETUP",
    WorkflowState.RESULT_VIEWER: "Workflow: RESULT_VIEWER",
    WorkflowState.CRYSTAL_VIEWER: "Workflow: CRYSTAL_VIEWER",
    WorkflowState.TRAJECTORY_VIEWER: "Workflow: TRAJECTORY_VIEWER",
}

_INPUT_SUFFIXES = {".gjf", ".com"}
_RESULT_SUFFIXES = {".log", ".out", ".fchk", ".fch", ".cube", ".cub", ".molden", ".mold"}
_TRAJECTORY_SUFFIXES = {".xyz", ".sdf"}


def workflow_state_label(state: WorkflowState | str) -> str:
    """Return the stable status-bar label for ``state``."""

    resolved = state if isinstance(state, WorkflowState) else WorkflowState(str(state))
    return _WORKFLOW_STATUS_LABELS[resolved]


def _metadata(mol: Molecule) -> Mapping[str, object]:
    data = getattr(mol, "metadata", None)
    return data if isinstance(data, Mapping) else {}


def _source_suffix(mol: Molecule) -> str:
    metadata = _metadata(mol)
    candidates = (
        getattr(mol, "path", ""),
        metadata.get(DOCUMENT_SOURCE_PATH_KEY),
        metadata.get("file_path"),
        metadata.get("editable_copy_of_source_path"),
    )
    for candidate in candidates:
        text = str(candidate or "").strip()
        if text:
            return Path(text).suffix.lower()
    return ""


def _source_format(mol: Molecule) -> str:
    return str(getattr(mol, "source_format", "") or "").strip().lower()


def _is_multistructure_trajectory(mol: Molecule) -> bool:
    metadata = _metadata(mol)
    source_format = _source_format(mol)
    suffix = _source_suffix(mol)
    if source_format not in {"xyz", "sdf"} and suffix not in _TRAJECTORY_SUFFIXES:
        return False
    if metadata.get("multi_structure_document"):
        return True
    if str(metadata.get(DOCUMENT_READ_ONLY_REASON_KEY, "")).strip().lower() == "multi_structure":
        return True
    for key in ("multi_structure_count", "frame_count", "trajectory_frame_count"):
        try:
            if int(metadata.get(key, 0) or 0) > 1:
                return True
        except Exception:
            continue
    return False


def workflow_state_for_molecule(mol: Optional[Molecule]) -> WorkflowState:
    """Infer the active workflow for ``mol`` without changing editability state.

    The order is intentionally stricter than the old document-kind mapping:
    calculation input files are editable molecules but belong to INPUT_SETUP,
    and multi-structure XYZ/SDF frames are molecule documents but belong to
    TRAJECTORY_VIEWER.  Explicit editable copies always return BUILDER.
    """

    if mol is None:
        return WorkflowState.EMPTY

    metadata = _metadata(mol)
    if metadata.get("editable_copy"):
        return WorkflowState.BUILDER

    source_format = _source_format(mol)
    suffix = _source_suffix(mol)
    kind = document_kind_for_molecule(mol)

    if _is_multistructure_trajectory(mol):
        return WorkflowState.TRAJECTORY_VIEWER

    if kind == DocumentKind.CRYSTAL or source_format == "cif" or suffix == ".cif":
        return WorkflowState.CRYSTAL_VIEWER

    if source_format == "gaussian_input" or suffix in _INPUT_SUFFIXES:
        return WorkflowState.INPUT_SETUP

    if kind == DocumentKind.CALCULATION or source_format in {
        "gaussian_log",
        "gaussian_fchk",
        "cube",
        "molden",
        "orca_output",
        "xtb_result",
        "psi4_output",
        "lammps_log",
        "lammps_dump",
    } or suffix in _RESULT_SUFFIXES:
        return WorkflowState.RESULT_VIEWER

    return WorkflowState.BUILDER
