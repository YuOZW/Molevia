from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from molecule_editor.config.constants import CRYSTAL_VIEW_LABELS
from molecule_editor.core.models import Bond
from molecule_editor.crystal.models import CrystalAtomInstance, CrystalStructure

CellRanges = Tuple[Tuple[int, int], Tuple[int, int], Tuple[int, int]]
CellShift = Tuple[int, int, int]

PACKING_MODES = frozenset({"unit_cell", "packing_1x1x1", "packing_2x2x2", "packing_3x3x3"})


@dataclass(frozen=True)
class CrystalDisplayRequest:
    """Inputs required to build a crystal display model.

    The request object is intentionally independent from Qt/VTK.  It is the
    boundary between GUI actions and crystal expansion algorithms, and will be
    the stable input shape for later service refactoring and optional native
    acceleration.
    """

    crystal: CrystalStructure
    mode: str = "unit_cell"
    color_by_molecule: bool = False
    molecule_preserving_packing: bool = True
    extra_metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CrystalDisplayResult:
    """Expanded crystal display data produced from a request."""

    request: CrystalDisplayRequest
    mode: str
    label: str
    instances: List[CrystalAtomInstance]
    cell_ranges: CellRanges
    precomputed_bonds: Optional[List[Bond]] = None
    instance_display_shifts: Optional[List[CellShift]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def ranges(self) -> CellRanges:
        """Backward-compatible alias used by older crystal display code."""
        return self.cell_ranges


def normalized_crystal_display_mode(mode: str) -> str:
    """Return a supported crystal display mode, preserving the legacy default."""
    if mode in CRYSTAL_VIEW_LABELS:
        return str(mode)
    return "unit_cell"


def build_crystal_display(request: CrystalDisplayRequest) -> CrystalDisplayResult:
    """Build expanded crystal instances and display metadata.

    This is a service-layer entry point.  It currently delegates to the existing
    packing helpers so visible output remains unchanged, but callers no longer
    need to know which helper also returns bonds or display-cell shifts.
    """
    mode = normalized_crystal_display_mode(request.mode)
    crystal = request.crystal
    label = CRYSTAL_VIEW_LABELS.get(mode, mode)
    precomputed_bonds: Optional[Sequence[Bond]] = None
    instance_display_shifts: Optional[List[CellShift]] = None

    try:
        crystal.metadata.pop("_last_complete_asymmetric_bonds", None)
    except Exception:
        pass

    from molecule_editor.crystal.raw_symmetry import RAW_SYMMETRY_MODES

    if mode in RAW_SYMMETRY_MODES:
        from molecule_editor.crystal.raw_symmetry import expand_raw_asu_symmetry_mode

        instances, ranges, display_shifts = expand_raw_asu_symmetry_mode(crystal, mode)
        instance_display_shifts = list(display_shifts)
        precomputed_bonds = None
    elif request.molecule_preserving_packing and mode in PACKING_MODES:
        from molecule_editor.crystal.molecular_packing import expand_complete_packing_molecules

        instances, ranges, packing_bonds, display_shifts = expand_complete_packing_molecules(crystal, mode)
        precomputed_bonds = list(packing_bonds)
        instance_display_shifts = list(display_shifts)
    else:
        from molecule_editor.crystal import packing as _packing

        instances, ranges = _packing._expand_crystal_instances(crystal, mode)
        if mode == "complete_asymmetric_molecules":
            try:
                precomputed_bonds = crystal.metadata.pop("_last_complete_asymmetric_bonds", None)
            except Exception:
                precomputed_bonds = None

    metadata = dict(request.extra_metadata)
    if mode in RAW_SYMMETRY_MODES:
        metadata["crystal_raw_symmetry_expansion"] = True

    return CrystalDisplayResult(
        request=request,
        mode=mode,
        label=label,
        instances=list(instances),
        cell_ranges=ranges,
        precomputed_bonds=None if precomputed_bonds is None else list(precomputed_bonds),
        instance_display_shifts=instance_display_shifts,
        metadata=metadata,
    )
