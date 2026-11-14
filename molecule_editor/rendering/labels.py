from __future__ import annotations

from dataclasses import dataclass
from typing import List

import molecule_editor.vtk_minimal as vtk

from molecule_editor.config.constants import MAX_LABEL_ATOMS
from molecule_editor.core.molecule_io import SYMBOL_TO_ATOMIC_NUMBER
from molecule_editor.core.models import Molecule


@dataclass
class LabelItem:
    index: int
    actor: vtk.vtkActor2D
    mapper: vtk.vtkTextMapper


def atom_label_text(mol: Molecule, index: int, mode: str) -> str:
    atom = mol.atoms[index]
    if mode == "atomic_number":
        return str(SYMBOL_TO_ATOMIC_NUMBER.get(atom.symbol, 0))
    if mode == "index":
        return str(index + 1)
    if mode == "element":
        return atom.symbol
    if mode == "charge":
        return f"{atom.charge:.3g}"
    if mode == "property":
        values = mol.metadata.get("property_label_values") or []
        try:
            value = values[index]
        except Exception:
            value = ""
        return str(value) if value not in (None, "") else ""
    return ""


def make_label_items(mol: Molecule, mode: str) -> List[LabelItem]:
    """Create at most MAX_LABEL_ATOMS 2D overlay labels.

    If the molecule is larger than MAX_LABEL_ATOMS, labels are intentionally
    disabled.  This avoids silently creating thousands of text actors and keeps
    the 50k-atom rendering path responsive.
    """
    if mode == "none" or len(mol.atoms) > MAX_LABEL_ATOMS:
        return []

    items: List[LabelItem] = []
    for i, _atom in enumerate(mol.atoms):
        text = atom_label_text(mol, i, mode)
        if not text:
            continue

        mapper = vtk.vtkTextMapper()
        mapper.SetInput(text)
        prop = mapper.GetTextProperty()
        prop.SetFontFamilyToArial()
        prop.SetFontSize(12)
        prop.BoldOn()
        prop.SetColor(0.0, 0.0, 0.0)
        if hasattr(prop, "SetBackgroundOpacity"):
            prop.SetBackgroundOpacity(0.0)
        if hasattr(prop, "SetJustificationToCentered"):
            prop.SetJustificationToCentered()
        if hasattr(prop, "SetVerticalJustificationToCentered"):
            prop.SetVerticalJustificationToCentered()
        if hasattr(prop, "ShadowOff"):
            prop.ShadowOff()

        actor = vtk.vtkActor2D()
        actor.SetMapper(mapper)
        actor.GetPositionCoordinate().SetCoordinateSystemToDisplay()
        if hasattr(actor, "PickableOff"):
            actor.PickableOff()
        items.append(LabelItem(i, actor, mapper))

    return items
