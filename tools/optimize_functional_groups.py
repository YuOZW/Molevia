"""Optimize the packaged functional-group coordinates with Molevia Quick Clean.

The default pipeline mirrors the application-wide Quick Clean action: the
deterministic internal cleaner is followed by RDKit UFF refinement when UFF
can parameterize the group. A group for which UFF is unavailable keeps its
internally cleaned coordinates, just as it does in the application.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import numpy as np

from molecule_editor.core.geometry_cleaner import (
    quick_clean_geometry,
    quick_clean_geometry_rdkit_mmff,
    quick_clean_geometry_rdkit_uff,
)
from molecule_editor.core.models import Atom, Bond, Molecule

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "molecule_editor" / "functional_groups.json"


def molecule_from_group(group: dict[str, Any]) -> Molecule:
    """Build a GUI-neutral molecule from one functional-group JSON item."""
    atoms = [
        Atom(
            str(atom["symbol"]),
            float(atom["x"]),
            float(atom["y"]),
            float(atom["z"]),
            float(atom.get("charge", 0.0)),
        )
        for atom in group["atoms"]
    ]
    bonds = [Bond(int(bond["i"]), int(bond["j"]), bond.get("order", 1)) for bond in group.get("bonds", [])]
    return Molecule(name=str(group.get("id", "functional_group")), path="", atoms=atoms, bonds=bonds)


def _refine_positions(molecule: Molecule, quick_positions: np.ndarray, refinement: str) -> tuple[np.ndarray, str]:
    """Apply an optional RDKit refinement to internally cleaned coordinates."""
    if refinement == "builtin":
        return quick_positions, "internal"

    original_positions = [atom.pos() for atom in molecule.atoms]
    try:
        for atom, position in zip(molecule.atoms, quick_positions):
            atom.set_pos(position)
        cleaner = quick_clean_geometry_rdkit_mmff if refinement == "mmff" else quick_clean_geometry_rdkit_uff
        positions, report = cleaner(molecule, max_iterations=500)
        if positions.shape != (len(molecule.atoms), 3):
            raise ValueError("RDKit optimization returned an unexpected coordinate count.")
        if not report.success:
            raise ValueError(report.message or "RDKit optimization did not succeed.")
        return positions, f"internal+{refinement}"
    except Exception:
        # RDKit refinement is optional in the main-window workflow as well.
        return quick_positions, "internal (RDKit refinement skipped)"
    finally:
        for atom, position in zip(molecule.atoms, original_positions):
            atom.set_pos(position)


def optimize_functional_groups(data: dict[str, Any], *, refinement: str = "uff") -> list[tuple[str, str]]:
    """Optimize every group in *data* in place and return method summaries.

    Invalid group data and a failed internal cleanup abort the entire operation,
    allowing the caller to leave the source JSON untouched.
    """
    if refinement not in {"builtin", "uff", "mmff"}:
        raise ValueError(f"Unsupported refinement: {refinement}")
    groups = data.get("groups")
    if not isinstance(groups, list):
        raise ValueError("functional-groups JSON must contain a 'groups' array.")

    summaries: list[tuple[str, str]] = []
    for group in groups:
        if not isinstance(group, dict):
            raise ValueError("Every functional group must be a JSON object.")
        molecule = molecule_from_group(group)
        positions, report = quick_clean_geometry(molecule, max_iterations=180, strength="normal")
        group_id = str(group.get("id", "functional_group"))
        if positions.shape != (len(molecule.atoms), 3) or not report.success:
            raise RuntimeError(f"{group_id}: internal Quick Clean failed: {report.message}")
        final_positions, method = _refine_positions(molecule, positions, refinement)
        if not np.all(np.isfinite(final_positions)):
            raise RuntimeError(f"{group_id}: optimizer returned non-finite coordinates.")
        for atom_data, position in zip(group["atoms"], final_positions):
            atom_data["x"] = float(position[0])
            atom_data["y"] = float(position[1])
            atom_data["z"] = float(position[2])
        summaries.append((group_id, method))
    return summaries


def write_json_atomically(path: Path, data: dict[str, Any]) -> None:
    """Write JSON through a sibling temporary file, preserving a valid source on failure."""
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    try:
        temporary_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", type=Path, default=DEFAULT_CONFIG_PATH, help="functional_groups.json to update")
    parser.add_argument("--refinement", choices=("builtin", "uff", "mmff"), default="uff", help="post-cleaning refinement (default: uff)")
    parser.add_argument("--write", action="store_true", help="write optimized coordinates; otherwise only validate and report")
    args = parser.parse_args()

    path = args.path.resolve()
    data = json.loads(path.read_text(encoding="utf-8"))
    summaries = optimize_functional_groups(data, refinement=args.refinement)
    if args.write:
        write_json_atomically(path, data)
    counts: dict[str, int] = {}
    for _group_id, method in summaries:
        counts[method] = counts.get(method, 0) + 1
    outcome = f"updated {path}" if args.write else f"validated {path} (use --write to update)"
    print(f"{outcome}: {len(summaries)} groups; " + ", ".join(f"{method}={count}" for method, count in sorted(counts.items())))


if __name__ == "__main__":
    main()
