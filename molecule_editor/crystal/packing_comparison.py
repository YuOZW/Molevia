from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from molecule_editor.core.models import Molecule
from molecule_editor.crystal.analysis import component_ids, kabsch_transform


@dataclass(frozen=True)
class PackingComparisonResult:
    reference_name: str
    mobile_name: str
    matched_atoms: int
    rmsd: float | None
    reference_components: int
    mobile_components: int
    notes: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "reference_name": self.reference_name,
            "mobile_name": self.mobile_name,
            "matched_atoms": self.matched_atoms,
            "rmsd": self.rmsd,
            "reference_components": self.reference_components,
            "mobile_components": self.mobile_components,
            "notes": list(self.notes),
        }


def _heavy_atom_positions(mol: Molecule, max_atoms: int | None = None) -> np.ndarray:
    pts = [a.pos() for a in mol.atoms if a.symbol != "H"]
    if not pts:
        pts = [a.pos() for a in mol.atoms]
    if max_atoms is not None:
        pts = pts[: max(0, int(max_atoms))]
    return np.asarray(pts, dtype=np.float64)


def compare_packing_shells(reference: Molecule, mobile: Molecule, *, max_atoms: int = 200) -> PackingComparisonResult:
    ref = _heavy_atom_positions(reference, max_atoms=max_atoms)
    mob = _heavy_atom_positions(mobile, max_atoms=max_atoms)
    n = min(len(ref), len(mob))
    notes: list[str] = []
    if len(ref) != len(mob):
        notes.append(f"heavy atom counts differ: {len(ref)} vs {len(mob)}")
    if n < 3:
        return PackingComparisonResult(
            reference.name,
            mobile.name,
            int(n),
            None,
            len(set(component_ids(reference))),
            len(set(component_ids(mobile))),
            tuple(notes + ["fewer than 3 matched atoms"]),
        )
    _r, _t, rmsd = kabsch_transform(ref[:n], mob[:n])
    return PackingComparisonResult(
        reference.name,
        mobile.name,
        int(n),
        float(rmsd),
        len(set(component_ids(reference))),
        len(set(component_ids(mobile))),
        tuple(notes),
    )


def packing_comparison_text(result: PackingComparisonResult) -> str:
    lines = ["Packing comparison", "=" * 32]
    lines.append(f"Reference: {result.reference_name}")
    lines.append(f"Mobile:    {result.mobile_name}")
    lines.append(f"Matched atoms: {result.matched_atoms}")
    lines.append(f"RMSD: {result.rmsd:.4f} Å" if result.rmsd is not None else "RMSD: —")
    lines.append(f"Components: reference={result.reference_components}, mobile={result.mobile_components}")
    if result.notes:
        lines.append("")
        lines.extend("Note: " + note for note in result.notes)
    return "\n".join(lines)
