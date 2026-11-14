from __future__ import annotations

from molecule_editor.core.models import Molecule
from molecule_editor.core.gaussian.models import TableColumn, TableData


def nmr_table_from_molecule(mol: Molecule) -> TableData:
    rows = []
    for item in mol.metadata.get("nmr_shieldings") or []:
        if not isinstance(item, dict):
            continue
        rows.append({
            "index": item.get("index"),
            "element": item.get("element"),
            "isotropic": item.get("isotropic"),
            "anisotropy": item.get("anisotropy"),
        })
    return TableData(
        title="NMR shielding",
        columns=(
            TableColumn("index", "Atom"),
            TableColumn("element", "Element"),
            TableColumn("isotropic", "Isotropic"),
            TableColumn("anisotropy", "Anisotropy"),
        ),
        rows=tuple(rows),
    )
