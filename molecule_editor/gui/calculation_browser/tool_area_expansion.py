from __future__ import annotations

"""Expansion-state scoping for calculation-browser tool sections.

Tool-section expansion is a user preference, but the scope must be broader than
one selected tree item and narrower than a global section key.  This module
keeps the scope aligned with the tool schema without adding item/molecule
identity to the build signature, so repeated structure selection can preserve
open sections without forcing full rebuilds.
"""

from collections.abc import Mapping
from typing import Any

from PySide6 import QtWidgets

from molecule_editor.core.documents import document_kind_for_molecule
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


def tool_section_expansion_scope(
    item: QtWidgets.QTreeWidgetItem | None,
    mol: Molecule | None,
    state: WorkflowState,
    kind: str,
) -> tuple[Any, ...]:
    """Return the stable scope used to persist section expansion state.

    The scope intentionally excludes ``id(item)`` and ``id(mol)``.  Gaussian
    optimization steps, CIF blocks, FCHK documents, ordinary molecules, and
    other structure classes therefore keep independent expansion memory while
    allowing same-kind selections to reuse the user's open/closed state.
    """

    metadata = _metadata(mol)
    source_format = str(getattr(mol, "source_format", "") or "").lower() if mol is not None else ""
    tree_kind = _schema_kind(kind)
    return (
        "tool_section_expansion.v1",
        state.value,
        tree_kind,
        _safe_document_kind_name(mol),
        source_format,
        str(metadata.get("job_type") or ""),
    )


def tool_section_state_key(scope: object | None, section_key: str) -> str:
    return f"{repr(scope)}::{section_key}"
