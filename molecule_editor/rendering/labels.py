from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Mapping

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


def make_label_items(mol: Molecule, mode: str, *, indices: Iterable[int] | None = None, text_by_index: Mapping[int, str] | None = None) -> List[LabelItem]:
    """Create at most MAX_LABEL_ATOMS 2D overlay labels.

    If the molecule is larger than MAX_LABEL_ATOMS, labels are intentionally
    disabled.  This avoids silently creating thousands of text actors and keeps
    the 50k-atom rendering path responsive.
    """
    if text_by_index is None:
        chosen = list(range(len(mol.atoms)) if indices is None else indices)
        if mode == "none" or len(chosen) > MAX_LABEL_ATOMS:
            return []
        text_by_index = {index: atom_label_text(mol, index, mode) for index in chosen}
    return [make_text_label(index, text) for index, text in list(text_by_index.items())[:MAX_LABEL_ATOMS] if text]


def make_text_label(index: int, text: str) -> LabelItem:
    mapper = vtk.vtkTextMapper()
    mapper.SetInput(text)
    prop = mapper.GetTextProperty()
    prop.SetFontFamilyToArial()
    prop.SetFontSize(12)
    prop.BoldOn()
    prop.SetColor(0.0, 0.0, 0.0)
    prop.SetBackgroundOpacity(0.0)
    prop.SetJustificationToCentered()
    prop.SetVerticalJustificationToCentered()
    prop.ShadowOff()

    actor = vtk.vtkActor2D()
    actor.SetMapper(mapper)
    actor.GetPositionCoordinate().SetCoordinateSystemToDisplay()
    actor.PickableOff()
    return LabelItem(index, actor, mapper)
