from __future__ import annotations

from molecule_editor.core.models import Molecule
from molecule_editor.core.gaussian.models import TableColumn, TableData


def charge_table_from_molecule(mol: Molecule) -> TableData:
    populations = mol.metadata.get("charge_populations") or {}
    kind = str(mol.metadata.get("charge_population_kind") or "")
    charges = populations.get(kind) if isinstance(populations, dict) and kind else None
    if not charges and isinstance(populations, dict):
        charges = populations.get("Mulliken") or populations.get("NPA") or next(iter(populations.values()), [])
    charges = charges or mol.metadata.get("mulliken_charges") or (mol.metadata.get("fchk") or {}).get("atomic_charges") or []
    rows = []
    for i, atom in enumerate(mol.atoms, start=1):
        charge = charges[i - 1] if i - 1 < len(charges) else getattr(atom, "charge", None)
        rows.append({"index": i, "element": atom.symbol, "charge": charge})
    return TableData(
        title="Atomic charges",
        columns=(TableColumn("index", "Atom"), TableColumn("element", "Element"), TableColumn("charge", "Charge")),
        rows=tuple(rows),
    )
