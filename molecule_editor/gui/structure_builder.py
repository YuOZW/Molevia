from __future__ import annotations

import json
import math
import itertools
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.config import elements as element_config
from molecule_editor.config.constants import (
    DEFAULT_BUILDER_ELEMENT_CONFIG_PATH,
    DEFAULT_FUNCTIONAL_GROUP_CONFIG_PATH,
)
from molecule_editor.core.builder_preferences import resolve_builder_template_path
from molecule_editor.builder.presentation import FUNCTIONAL_GROUP_ICON_SIZE, PERIODIC_GEOMETRY_ICON_SIZE
from molecule_editor.builder.state import BuilderState, sanitize_builder_tool, tool_for_block_source
from molecule_editor.core.models import Atom, Bond, Molecule, bond_effective_valence_order, normalize_bond_order
from molecule_editor.core.molecule_io import SYMBOL_TO_ATOMIC_NUMBER
from molecule_editor.gui.app_icon import apply_app_icon
from molecule_editor.gui.molecule_view import VTKMoleculeView
from molecule_editor.gui.icon_registry import load_icon
from molecule_editor.utils.geometry import unit_vector


@dataclass(frozen=True)
class BuildingBlock:
    name: str
    block_id: str
    replacement: str
    atoms: tuple[Atom, ...]
    bonds: tuple[Bond, ...]
    central_atom_index: int = 0
    image_path: str = ""
    source: str = "building_blocks"
    # Appended for positional compatibility with pre-1.2.32 extensions.
    leaving_hydrogen_index: Optional[int] = None


# The original SVG migration displayed geometry and functional-group icons at
# 88x59. beta 1.2.32 applies the requested 1.2x and 2.0x scales while keeping
# the vector artwork's aspect ratio.
PERIODIC_CANDIDATE_BUTTON_WIDTH, PERIODIC_CANDIDATE_BUTTON_HEIGHT = PERIODIC_GEOMETRY_ICON_SIZE
PERIODIC_CANDIDATE_BUTTON_SIZE = QtCore.QSize(*PERIODIC_GEOMETRY_ICON_SIZE)
PERIODIC_CANDIDATE_ICON_SIZE = QtCore.QSize(*PERIODIC_GEOMETRY_ICON_SIZE)
FUNCTIONAL_GROUP_BUTTON_WIDTH, FUNCTIONAL_GROUP_BUTTON_HEIGHT = FUNCTIONAL_GROUP_ICON_SIZE
FUNCTIONAL_GROUP_BUTTON_SIZE = QtCore.QSize(*FUNCTIONAL_GROUP_ICON_SIZE)
FUNCTIONAL_GROUP_ICON_QSIZE = QtCore.QSize(*FUNCTIONAL_GROUP_ICON_SIZE)
# Compatibility names retained for older extensions/tests.
CANDIDATE_BUTTON_WIDTH = FUNCTIONAL_GROUP_BUTTON_WIDTH
CANDIDATE_BUTTON_HEIGHT = FUNCTIONAL_GROUP_BUTTON_HEIGHT
CANDIDATE_BUTTON_SIZE = QtCore.QSize(*FUNCTIONAL_GROUP_ICON_SIZE)
CANDIDATE_ICON_SIZE = QtCore.QSize(*FUNCTIONAL_GROUP_ICON_SIZE)
FUNCTIONAL_GROUP_COLUMNS = 4


def _config_base_dir() -> Path:
    return DEFAULT_FUNCTIONAL_GROUP_CONFIG_PATH.parent


def _resolve_resource_path(path_text: str) -> Path:
    p = Path(path_text)
    if p.is_absolute():
        return p
    return _config_base_dir() / p


def _text_color_for_rgb(rgb: tuple[float, float, float]) -> str:
    r, g, b = [max(0, min(255, round(c * 255))) for c in rgb]
    # Perceptual luminance threshold.
    return "#000000" if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else "#ffffff"


def _as_qsize(size: Union[int, QtCore.QSize]) -> QtCore.QSize:
    if isinstance(size, QtCore.QSize):
        return QtCore.QSize(size)
    side = int(size)
    return QtCore.QSize(side, side)


def _load_icon(image_path: str, size: Union[int, QtCore.QSize] = 72) -> QtGui.QIcon:
    """Load a builder SVG at the requested logical size.

    QIcon keeps the SVG as a vector source and renders an appropriately scaled
    pixmap for each device pixel ratio. This avoids the fixed-resolution blur
    that occurred when builder assets were pre-rasterized PNG files.
    """

    icon_size = _as_qsize(size)
    if image_path:
        path = _resolve_resource_path(image_path)
        if path.exists() and path.suffix.lower() == ".svg":
            icon = QtGui.QIcon(str(path))
            if not icon.isNull():
                return icon
    pixmap = QtGui.QPixmap(icon_size)
    pixmap.fill(QtGui.QColor("white"))
    painter = QtGui.QPainter(pixmap)
    try:
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QtGui.QPen(QtGui.QColor(150, 150, 150), 2))
        painter.drawRect(1, 1, icon_size.width() - 2, icon_size.height() - 2)
        painter.setPen(QtGui.QColor(60, 60, 60))
        painter.drawText(pixmap.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, "No\nImage")
    finally:
        painter.end()
    return QtGui.QIcon(pixmap)


def _make_block_tool_button(
    block: BuildingBlock,
    icon_size: Union[int, QtCore.QSize] = 76,
    *,
    text_under_icon: bool = True,
    button_padding: int = 4,
    button_margin: int = 34,
    button_size: Optional[QtCore.QSize] = None,
) -> QtWidgets.QToolButton:
    button = QtWidgets.QToolButton()
    icon_qsize = _as_qsize(icon_size)
    button.setText(block.name)
    button.setIcon(_load_icon(block.image_path, icon_qsize))
    button.setIconSize(icon_qsize)
    if button_size is not None:
        fixed_size = QtCore.QSize(button_size)
    elif text_under_icon:
        fixed_size = QtCore.QSize(
            icon_qsize.width() + button_margin,
            icon_qsize.height() + button_margin + 4,
        )
    else:
        # Geometry/functional-group candidates are primarily visual.  Use an
        # icon-only button so the supplied SVG can occupy the full 3:2 button
        # area; the name remains available through tooltip/accessibility text.
        fixed_size = QtCore.QSize(
            icon_qsize.width() + button_margin,
            icon_qsize.height() + button_margin,
        )

    if text_under_icon:
        button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
    else:
        button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonIconOnly)
    button.setCheckable(True)
    button.setMinimumSize(fixed_size)
    button.setMaximumSize(fixed_size)
    button.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
    button.setToolTip(block.name)
    button.setAccessibleName(block.name)
    button.setStyleSheet(
        f"QToolButton {{ border: 1px solid #888; border-radius: 5px; padding: {button_padding}px; background: #f8f8f8; }}"
        f"QToolButton:hover {{ border: 2px solid #0078d7; padding: {button_padding}px; }}"
        f"QToolButton:checked {{ border: 3px solid #00aa44; padding: {button_padding}px; background: #ecfff0; }}"
    )
    return button


def _fallback_blocks() -> list[BuildingBlock]:
    atoms = (
        Atom("C", 0.0000, 0.0000, 0.0000),
        Atom("H", 0.6291, 0.6291, 0.6291),
        Atom("H", 0.6291, -0.6291, -0.6291),
        Atom("H", -0.6291, 0.6291, -0.6291),
        Atom("H", -0.6291, -0.6291, 0.6291),
    )
    bonds = (Bond(0, 1, 1), Bond(0, 2, 1), Bond(0, 3, 1), Bond(0, 4, 1))
    return [BuildingBlock(
        name="メタン／メチル",
        block_id="methyl",
        replacement="methyl",
        atoms=atoms,
        bonds=bonds,
        central_atom_index=0,
        leaving_hydrogen_index=1,
    )]


def _atom_from_config(data: dict) -> Atom:
    return Atom(
        str(data.get("symbol", "C")),
        float(data.get("x", 0.0)),
        float(data.get("y", 0.0)),
        float(data.get("z", 0.0)),
        float(data.get("charge", 0.0)),
    )


def _bond_from_config(data: dict) -> Bond:
    return Bond(int(data.get("i", 0)), int(data.get("j", 0)), normalize_bond_order(data.get("order", 1)))


def _template_atom_from_config(data: dict, symbol: str) -> Atom:
    atom_symbol = str(data.get("symbol", "X"))
    if atom_symbol == "X":
        atom_symbol = symbol
    return Atom(
        atom_symbol,
        float(data.get("x", 0.0)),
        float(data.get("y", 0.0)),
        float(data.get("z", 0.0)),
        float(data.get("charge", 0.0)),
    )


def _covalent_radius(symbol: str) -> float:
    try:
        return float(element_config.ELEMENT_CONFIG.covalent_radius(symbol))
    except Exception:
        return 0.77


def _bond_length(symbol_a: str, symbol_b: str, order: int = 1) -> float:
    base = _covalent_radius(symbol_a) + _covalent_radius(symbol_b)
    factor = {1: 1.00, 2: 0.88, 3: 0.78, 4: 0.93}.get(normalize_bond_order(order), 1.00)
    return max(0.35, base * factor)


def _scaled_template_atoms(atoms: tuple[Atom, ...], bonds: tuple[Bond, ...], central: int) -> tuple[Atom, ...]:
    """Scale normalized X-H template coordinates to element-specific bond lengths.

    Geometry templates store directions in normalized units.  Here the distance
    from the central atom to directly bonded atoms is adjusted using covalent
    radii, e.g. X-H = r_cov(X) + r_cov(H).  Non-direct atoms keep their template
    relationship because current builder templates are star-shaped hydrides.
    """
    if not atoms or central < 0 or central >= len(atoms):
        return atoms

    positions = [np.asarray(atom.pos(), dtype=np.float64) for atom in atoms]
    center = positions[central]
    scaled = list(positions)

    for bond in bonds:
        i, j = int(bond.i), int(bond.j)
        if i == central:
            other = j
        elif j == central:
            other = i
        else:
            continue
        if other < 0 or other >= len(atoms):
            continue
        direction = positions[other] - center
        norm = float(np.linalg.norm(direction))
        if norm < 1.0e-10:
            continue
        length = _bond_length(atoms[central].symbol, atoms[other].symbol, int(bond.order))
        scaled[other] = center + direction / norm * length

    return tuple(
        Atom(atom.symbol, float(pos[0]), float(pos[1]), float(pos[2]), atom.charge)
        for atom, pos in zip(atoms, scaled)
    )


def _configured_leaving_hydrogen_index(
    data: dict,
    atoms: tuple[Atom, ...],
    bonds: tuple[Bond, ...],
    central: int,
) -> Optional[int]:
    raw = data.get("leaving_hydrogen_index")
    if raw is None:
        return None
    try:
        index = int(raw)
    except (TypeError, ValueError):
        return None
    if index < 0 or index >= len(atoms) or atoms[index].symbol.upper() != "H":
        return None
    degree = 0
    bonded_to_central = False
    for bond in bonds:
        i, j = int(bond.i), int(bond.j)
        if index in {i, j}:
            degree += 1
        if {i, j} == {index, int(central)}:
            bonded_to_central = True
    return index if degree == 1 and bonded_to_central else None


def _block_from_template(template: dict, symbol: str) -> Optional[BuildingBlock]:
    if not isinstance(template, dict):
        return None
    atoms = tuple(_template_atom_from_config(a, symbol) for a in template.get("atoms", []))
    bonds = tuple(_bond_from_config(b) for b in template.get("bonds", []))
    if not atoms:
        return None
    central = int(template.get("central_atom_index", 0))
    if central < 0 or central >= len(atoms):
        central = 0
    atoms = _scaled_template_atoms(atoms, bonds, central)
    template_id = str(template.get("id", "geometry"))
    template_name = str(template.get("name", template_id))
    name = template_name.replace("X", symbol)
    return BuildingBlock(
        name=name,
        block_id=f"{symbol.lower()}_{template_id}",
        replacement=str(template.get("replacement", "attach")),
        atoms=atoms,
        bonds=bonds,
        central_atom_index=central,
        leaving_hydrogen_index=_configured_leaving_hydrogen_index(template, atoms, bonds, central),
        image_path=str(template.get("image", "")),
        source="periodic_table",
    )



def _block_from_config(item: dict, source: str, default_replacement: str = "attach") -> Optional[BuildingBlock]:
    if not isinstance(item, dict):
        return None
    atoms = tuple(_atom_from_config(a) for a in item.get("atoms", []))
    bonds = tuple(_bond_from_config(b) for b in item.get("bonds", []))
    if not atoms:
        return None
    central = int(item.get("central_atom_index", item.get("connection_atom_index", 0)))
    if central < 0 or central >= len(atoms):
        central = 0
    return BuildingBlock(
        name=str(item.get("name", item.get("id", "構造部品"))),
        block_id=str(item.get("id", item.get("name", "block"))),
        replacement=str(item.get("replacement", default_replacement)),
        atoms=atoms,
        bonds=bonds,
        central_atom_index=central,
        leaving_hydrogen_index=_configured_leaving_hydrogen_index(item, atoms, bonds, central),
        image_path=str(item.get("image", "")),
        source=source,
    )




def load_element_geometry_blocks(path: Optional[str] = None) -> dict[str, list[BuildingBlock]]:
    config_path = DEFAULT_BUILDER_ELEMENT_CONFIG_PATH if path is None else DEFAULT_BUILDER_ELEMENT_CONFIG_PATH.parent / path
    out: dict[str, list[BuildingBlock]] = {}
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))

        # Preferred v2 schema:
        #   geometry_templates: common XHn geometry definitions
        #   element_options: symbol -> list[template_id]
        templates = {
            str(t.get("id")): t
            for t in data.get("geometry_templates", [])
            if isinstance(t, dict) and t.get("id")
        }
        element_options = data.get("element_options", {})
        if templates and isinstance(element_options, dict):
            for symbol, option_ids in element_options.items():
                symbol = str(symbol).strip()
                if not symbol:
                    continue
                blocks: list[BuildingBlock] = []
                for template_id in option_ids:
                    template = templates.get(str(template_id))
                    if template is None:
                        continue
                    block = _block_from_template(template, symbol)
                    if block is not None:
                        blocks.append(block)
                if blocks:
                    out[symbol] = blocks
            return out

        # Backward-compatible v1 schema retained for user-customized older files.
        for element in data.get("elements", []):
            if not isinstance(element, dict):
                continue
            symbol = str(element.get("symbol", "")).strip()
            if not symbol:
                continue
            blocks: list[BuildingBlock] = []
            for geom in element.get("geometries", []):
                if not isinstance(geom, dict):
                    continue
                geom = dict(geom)
                geom.setdefault("id", f"{symbol}_{len(blocks)}")
                geom.setdefault("name", f"{symbol} geometry")
                geom.setdefault("replacement", "attach")
                block = _block_from_config(geom, "periodic_table", default_replacement="attach")
                if block is not None:
                    blocks.append(block)
            if blocks:
                out[symbol] = blocks
    except Exception:
        pass
    return out



def load_functional_group_blocks(path: Optional[str] = None) -> list[BuildingBlock]:
    config_path = resolve_builder_template_path(path)
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
        raw = data.get("groups", [])
        blocks = [
            block for item in raw
            if (block := _block_from_config(item, "functional_groups", default_replacement="attach")) is not None
        ]
        return blocks
    except Exception:
        return []


def _atom_only_element_block(symbol: str) -> BuildingBlock:
    """Fallback geometry for elements not listed in builder_elements.json."""
    symbol = str(symbol).strip()
    return BuildingBlock(
        name=f"{symbol}（原子）",
        block_id=f"{symbol.lower()}_atom",
        replacement="attach",
        atoms=(Atom(symbol, 0.0, 0.0, 0.0),),
        bonds=(),
        central_atom_index=0,
        leaving_hydrogen_index=None,
        image_path="",
        source="periodic_table",
    )


def ensure_all_element_geometry_blocks(blocks: dict[str, list[BuildingBlock]]) -> dict[str, list[BuildingBlock]]:
    """Ensure every element with a known atomic number can be selected.

    User-defined/common geometries from builder_elements.json remain first.
    Elements without a config entry receive an atom-only fallback block.
    """
    out = {str(sym): list(items) for sym, items in blocks.items()}
    for sym, _z in sorted(SYMBOL_TO_ATOMIC_NUMBER.items(), key=lambda kv: kv[1]):
        if sym not in out or not out[sym]:
            out[sym] = [_atom_only_element_block(sym)]
    return out


def molecule_from_block(block: BuildingBlock) -> Molecule:
    atoms = [Atom(a.symbol, a.x, a.y, a.z, a.charge) for a in block.atoms]
    bonds = [Bond(b.i, b.j, b.order) for b in block.bonds]
    return Molecule(
        name=block.name,
        path="",
        atoms=atoms,
        bonds=bonds,
        source_format="building_block",
        metadata={
            "building_block_id": block.block_id,
            "builder_source": block.source,
            "leaving_hydrogen_index": block.leaving_hydrogen_index,
        },
    )


_PERIODIC_TABLE_POSITIONS = {
    "H": (0, 0), "He": (0, 17),
    "Li": (1, 0), "Be": (1, 1), "B": (1, 12), "C": (1, 13), "N": (1, 14), "O": (1, 15), "F": (1, 16), "Ne": (1, 17),
    "Na": (2, 0), "Mg": (2, 1), "Al": (2, 12), "Si": (2, 13), "P": (2, 14), "S": (2, 15), "Cl": (2, 16), "Ar": (2, 17),
    "K": (3, 0), "Ca": (3, 1), "Sc": (3, 2), "Ti": (3, 3), "V": (3, 4), "Cr": (3, 5), "Mn": (3, 6), "Fe": (3, 7), "Co": (3, 8), "Ni": (3, 9), "Cu": (3, 10), "Zn": (3, 11), "Ga": (3, 12), "Ge": (3, 13), "As": (3, 14), "Se": (3, 15), "Br": (3, 16), "Kr": (3, 17),
    "Rb": (4, 0), "Sr": (4, 1), "Y": (4, 2), "Zr": (4, 3), "Nb": (4, 4), "Mo": (4, 5), "Tc": (4, 6), "Ru": (4, 7), "Rh": (4, 8), "Pd": (4, 9), "Ag": (4, 10), "Cd": (4, 11), "In": (4, 12), "Sn": (4, 13), "Sb": (4, 14), "Te": (4, 15), "I": (4, 16), "Xe": (4, 17),
    "Cs": (5, 0), "Ba": (5, 1), "La": (5, 2), "Hf": (5, 3), "Ta": (5, 4), "W": (5, 5), "Re": (5, 6), "Os": (5, 7), "Ir": (5, 8), "Pt": (5, 9), "Au": (5, 10), "Hg": (5, 11), "Tl": (5, 12), "Pb": (5, 13), "Bi": (5, 14), "Po": (5, 15), "At": (5, 16), "Rn": (5, 17),
    "Fr": (6, 0), "Ra": (6, 1), "Ac": (6, 2), "Rf": (6, 3), "Db": (6, 4), "Sg": (6, 5), "Bh": (6, 6), "Hs": (6, 7), "Mt": (6, 8), "Ds": (6, 9), "Rg": (6, 10), "Cn": (6, 11), "Nh": (6, 12), "Fl": (6, 13), "Mc": (6, 14), "Lv": (6, 15), "Ts": (6, 16), "Og": (6, 17),
    "Ce": (7, 3), "Pr": (7, 4), "Nd": (7, 5), "Pm": (7, 6), "Sm": (7, 7), "Eu": (7, 8), "Gd": (7, 9), "Tb": (7, 10), "Dy": (7, 11), "Ho": (7, 12), "Er": (7, 13), "Tm": (7, 14), "Yb": (7, 15), "Lu": (7, 16),
    "Th": (8, 3), "Pa": (8, 4), "U": (8, 5), "Np": (8, 6), "Pu": (8, 7), "Am": (8, 8), "Cm": (8, 9), "Bk": (8, 10), "Cf": (8, 11), "Es": (8, 12), "Fm": (8, 13), "Md": (8, 14), "No": (8, 15), "Lr": (8, 16),
}


_DEFAULT_GEOMETRY_BY_SYMBOL = {
    "H": "atom",
    "B": "xh3_planar",
    "C": "xh4_tetrahedral",
    "N": "xh3_pyramidal",
    "O": "xh2_bent",
    "F": "xh_linear",
    "Si": "xh4_tetrahedral",
    "P": "xh3_pyramidal",
    "S": "xh2_bent",
    "Cl": "xh_linear",
    "Br": "xh_linear",
    "I": "xh_linear",
}
for _sym in ("Li", "Na", "K", "Rb", "Cs", "Fr"):
    _DEFAULT_GEOMETRY_BY_SYMBOL[_sym] = "xh_linear"
for _sym in ("Be", "Mg", "Ca", "Sr", "Ba", "Ra"):
    _DEFAULT_GEOMETRY_BY_SYMBOL[_sym] = "xh2_linear"
for _sym in ("Al", "Ga", "In", "Tl", "Nh"):
    _DEFAULT_GEOMETRY_BY_SYMBOL[_sym] = "xh3_planar"
for _sym in ("Ge", "Sn", "Pb", "Fl"):
    _DEFAULT_GEOMETRY_BY_SYMBOL[_sym] = "xh4_tetrahedral"
for _sym in ("As", "Sb", "Bi", "Mc"):
    _DEFAULT_GEOMETRY_BY_SYMBOL[_sym] = "xh3_pyramidal"
for _sym in ("Se", "Te", "Po", "Lv"):
    _DEFAULT_GEOMETRY_BY_SYMBOL[_sym] = "xh2_bent"
for _sym in ("At", "Ts"):
    _DEFAULT_GEOMETRY_BY_SYMBOL[_sym] = "xh_linear"
for _sym in (
    "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
    "Y", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd",
    "La", "Ce", "Pr", "Nd", "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb", "Lu",
    "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
    "Ac", "Th", "Pa", "U", "Np", "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm", "Md", "No", "Lr",
    "Rf", "Db", "Sg", "Bh", "Hs", "Mt", "Ds", "Rg", "Cn",
):
    _DEFAULT_GEOMETRY_BY_SYMBOL[_sym] = "xh6_octahedral"


def _template_id_from_block(block: BuildingBlock) -> str:
    prefix = f"{block.atoms[block.central_atom_index].symbol.lower()}_"
    if block.block_id.startswith(prefix):
        return block.block_id[len(prefix):]
    return block.block_id.rsplit("_", 1)[-1]


class PeriodicGeometrySelector(QtWidgets.QWidget):
    blockActivated = QtCore.Signal(object)
    blockSelected = QtCore.Signal(object)
    _last_geometry_by_symbol: dict[str, str] = {}

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self._element_blocks = ensure_all_element_geometry_blocks(load_element_geometry_blocks())
        self._selected_block: Optional[BuildingBlock] = None
        self._selected_symbol = ""
        self._geometry_buttons: list[QtWidgets.QToolButton] = []
        self._geometry_button_blocks: dict[int, tuple[BuildingBlock, QtWidgets.QToolButton]] = {}

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 8, 0, 8)
        outer.setSpacing(6)
        description = QtWidgets.QLabel("元素を周期表から選択し、下のボタンから立体を選択してください。")
        outer.addWidget(description)

        grid_widget = QtWidgets.QWidget()
        self.periodic_grid_widget = grid_widget
        grid = QtWidgets.QGridLayout(grid_widget)
        self.periodic_grid = grid
        grid.setHorizontalSpacing(2)
        grid.setVerticalSpacing(2)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setAlignment(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop)

        self._element_buttons: dict[str, QtWidgets.QPushButton] = {}
        available = set(self._element_blocks)

        for col in range(18):
            grid.setColumnStretch(col, 1)
            label = QtWidgets.QLabel(str(col + 1))
            label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet("color: #666; font-size: 9px;")
            grid.addWidget(label, 0, col)

        symbols = [sym for sym, _z in sorted(SYMBOL_TO_ATOMIC_NUMBER.items(), key=lambda kv: kv[1])]
        for sym in symbols:
            pos = _PERIODIC_TABLE_POSITIONS.get(sym)
            if pos is None:
                continue
            row, col = pos
            z = SYMBOL_TO_ATOMIC_NUMBER.get(sym, 0)
            rgb = element_config.ELEMENT_CONFIG.color(sym, "Default")
            bg = "#{:02x}{:02x}{:02x}".format(*(int(max(0, min(255, round(c * 255)))) for c in rgb))
            fg = _text_color_for_rgb(rgb)
            button = QtWidgets.QPushButton(f"{z}\n{sym}")
            button.setMinimumSize(30, 27)
            button.setMaximumHeight(30)
            button.setSizePolicy(
                QtWidgets.QSizePolicy.Policy.Expanding,
                QtWidgets.QSizePolicy.Policy.Fixed,
            )
            button.setToolTip(f"{sym}  原子番号 {z}")
            button.setCheckable(True)
            button.setEnabled(True)
            style_sheet = (
                "QPushButton {"
                f"background-color: {bg};"
                f"color: {fg};"
                "border: 1px solid #777;"
                "border-radius: 3px;"
                "font-weight: bold;"
                "font-size: 9px;"
                "padding: 0px;"
                "}"
                "QPushButton:hover {"
                "border: 2px solid #0078d7;"
                "}"
                "QPushButton:checked {"
                "border: 3px solid #00aa44;"
                "}"
            )
            button.setStyleSheet(style_sheet)
            button.clicked.connect(lambda _checked=False, s=sym: self._select_element(s))
            grid.addWidget(button, row + 1, col)
            self._element_buttons[sym] = button

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumHeight(340)
        scroll.setAlignment(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(grid_widget)
        outer.addWidget(scroll, 1)

        self.element_label = QtWidgets.QLabel("元素を選択してください")
        outer.addWidget(self.element_label)

        self.geometry_scroll = QtWidgets.QScrollArea()
        self.geometry_scroll.setWidgetResizable(True)
        self.geometry_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.geometry_scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.geometry_scroll.setMinimumHeight(PERIODIC_CANDIDATE_BUTTON_HEIGHT + 20)
        self.geometry_scroll.setMaximumHeight(PERIODIC_CANDIDATE_BUTTON_HEIGHT + 28)

        self.geometry_widget = QtWidgets.QWidget()
        self.geometry_layout = QtWidgets.QHBoxLayout(self.geometry_widget)
        self.geometry_layout.setContentsMargins(0, 0, 0, 0)
        self.geometry_layout.setSpacing(4)
        self.geometry_layout.addStretch(1)
        self.geometry_scroll.setWidget(self.geometry_widget)
        outer.addWidget(self.geometry_scroll, 0)

        self.ok_button = QtWidgets.QPushButton("OK")
        self.ok_button.setToolTip("選択した立体候補をビルディングブロックとして使用します。")
        self.ok_button.clicked.connect(self.activate_selected_block)
        ok_row = QtWidgets.QHBoxLayout()
        ok_row.addStretch(1)
        ok_row.addWidget(self.ok_button)
        outer.addLayout(ok_row)

        default_symbol = "C" if "C" in self._element_blocks else next(iter(self._element_blocks), "")
        if default_symbol:
            self._select_element(default_symbol)

    def _clear_geometry_buttons(self) -> None:
        while self.geometry_layout.count():
            item = self.geometry_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._geometry_buttons = []
        self._geometry_button_blocks = {}

    def _set_selected_geometry_button(self, selected_button: Optional[QtWidgets.QToolButton]) -> None:
        for button in self._geometry_buttons:
            button.setChecked(button is selected_button)

    def _clear_geometry_block_selection(self) -> None:
        self._selected_block = None
        self._set_selected_geometry_button(None)

    def _select_geometry_block(self, block: BuildingBlock, button: QtWidgets.QToolButton, *, emit: bool = True) -> None:
        self._selected_block = block
        if self._selected_symbol:
            self.__class__._last_geometry_by_symbol[self._selected_symbol] = _template_id_from_block(block)
        self._set_selected_geometry_button(button)
        if emit:
            self.blockSelected.emit(block)

    def sync_displayed_block(self, block: Optional[BuildingBlock]) -> None:
        if block is None or block.source != "periodic_table":
            self._clear_geometry_block_selection()
            return

        symbol = block.atoms[block.central_atom_index].symbol if block.atoms else ""
        if symbol and symbol != self._selected_symbol:
            self._select_element(
                symbol,
                selected_block_id=block.block_id,
                emit_selection=False,
            )
            return

        for candidate, button in self._geometry_button_blocks.values():
            if candidate.source == block.source and candidate.block_id == block.block_id:
                self._select_geometry_block(candidate, button, emit=False)
                return
        self._clear_geometry_block_selection()

    def _activate_geometry_block(self, block: BuildingBlock, button: QtWidgets.QToolButton) -> None:
        self._select_geometry_block(block, button)
        self.blockActivated.emit(block)

    def activate_selected_block(self) -> None:
        if self._selected_block is not None:
            self.blockActivated.emit(self._selected_block)

    def _select_element(self, symbol: str, *, selected_block_id: Optional[str] = None, emit_selection: bool = True) -> None:
        if symbol not in self._element_blocks:
            self._element_blocks[symbol] = [_atom_only_element_block(symbol)]
        self._selected_symbol = symbol
        for s, button in self._element_buttons.items():
            button.setChecked(s == symbol)
        blocks = self._element_blocks.get(symbol, [])
        self.element_label.setText(f"{symbol}: 立体候補")
        self._clear_geometry_buttons()

        target_template = self.__class__._last_geometry_by_symbol.get(
            symbol,
            _DEFAULT_GEOMETRY_BY_SYMBOL.get(symbol, "atom"),
        )
        fallback_button: Optional[QtWidgets.QToolButton] = None
        fallback_block: Optional[BuildingBlock] = None
        selected_button: Optional[QtWidgets.QToolButton] = None
        selected_block: Optional[BuildingBlock] = None
        for block in blocks:
            button = _make_block_tool_button(
                block,
                icon_size=PERIODIC_CANDIDATE_ICON_SIZE,
                text_under_icon=False,
                button_padding=0,
                button_size=PERIODIC_CANDIDATE_BUTTON_SIZE,
            )
            button.clicked.connect(lambda _checked=False, b=block, btn=button: self._activate_geometry_block(b, btn))
            button.installEventFilter(self)
            self._geometry_button_blocks[id(button)] = (block, button)
            self.geometry_layout.addWidget(button)
            self._geometry_buttons.append(button)
            if fallback_button is None:
                fallback_button = button
                fallback_block = block
            if selected_block_id is not None:
                if block.block_id == selected_block_id:
                    selected_button = button
                    selected_block = block
            elif _template_id_from_block(block) == target_template:
                selected_button = button
                selected_block = block

        self.geometry_layout.addStretch(1)
        if selected_button is not None and selected_block is not None:
            self._select_geometry_block(selected_block, selected_button, emit=emit_selection)
        elif selected_block_id is not None:
            self._clear_geometry_block_selection()
        elif fallback_button is not None and fallback_block is not None:
            self._select_geometry_block(fallback_block, fallback_button, emit=emit_selection)

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if event.type() == QtCore.QEvent.Type.MouseButtonDblClick:
            candidate = self._geometry_button_blocks.get(id(watched))
            if candidate is not None:
                block, button = candidate
                mouse_event = event if isinstance(event, QtGui.QMouseEvent) else None
                if mouse_event is None or mouse_event.button() == QtCore.Qt.MouseButton.LeftButton:
                    self._select_geometry_block(block, button)
                    self.blockActivated.emit(block)
                    return True
        return super().eventFilter(watched, event)

    def selected_block(self) -> Optional[BuildingBlock]:
        return self._selected_block


class PeriodicGeometryDialog(QtWidgets.QDialog):
    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.setWindowTitle("周期表")
        self.resize(820, 600)
        layout = QtWidgets.QVBoxLayout(self)
        self.selector = PeriodicGeometrySelector(self)
        layout.addWidget(self.selector)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText("キャンセル")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.selector.blockActivated.connect(self._accept_block)

    def _accept_block(self, _block: BuildingBlock) -> None:
        self.accept()

    def selected_block(self) -> Optional[BuildingBlock]:
        return self.selector.selected_block()


class FunctionalGroupSelector(QtWidgets.QWidget):
    blockActivated = QtCore.Signal(object)
    blockSelected = QtCore.Signal(object)
    def __init__(self, parent: Optional[QtWidgets.QWidget] = None, *, template_path: Optional[str] = None) -> None:
        super().__init__(parent)
        self._blocks = load_functional_group_blocks(template_path)
        self._selected_block: Optional[BuildingBlock] = self._blocks[0] if self._blocks else None
        self._group_buttons: list[QtWidgets.QToolButton] = []
        self._group_button_blocks: dict[int, tuple[BuildingBlock, QtWidgets.QToolButton]] = {}

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        label = QtWidgets.QLabel("官能基を選択してください。")
        layout.addWidget(label)

        self.group_scroll = QtWidgets.QScrollArea()
        self.group_scroll.setWidgetResizable(True)
        self.group_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.group_scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.group_scroll.setMinimumHeight(FUNCTIONAL_GROUP_BUTTON_HEIGHT * 2 + 12)

        self.group_widget = QtWidgets.QWidget()
        self.group_layout = QtWidgets.QGridLayout(self.group_widget)
        self.group_layout.setContentsMargins(0, 0, 0, 0)
        self.group_layout.setHorizontalSpacing(4)
        self.group_layout.setVerticalSpacing(4)

        for index, block in enumerate(self._blocks):
            button = _make_block_tool_button(
                block,
                icon_size=FUNCTIONAL_GROUP_ICON_QSIZE,
                text_under_icon=False,
                button_padding=0,
                button_size=FUNCTIONAL_GROUP_BUTTON_SIZE,
            )
            button.clicked.connect(lambda _checked=False, b=block, btn=button: self._activate_group_block(b, btn))
            button.installEventFilter(self)
            self._group_button_blocks[id(button)] = (block, button)
            row, column = divmod(index, FUNCTIONAL_GROUP_COLUMNS)
            self.group_layout.addWidget(button, row, column)
            self._group_buttons.append(button)
        for column in range(FUNCTIONAL_GROUP_COLUMNS):
            self.group_layout.setColumnStretch(column, 0)
        self.group_layout.setRowStretch((len(self._blocks) + FUNCTIONAL_GROUP_COLUMNS - 1) // FUNCTIONAL_GROUP_COLUMNS, 1)

        self.group_scroll.setWidget(self.group_widget)
        layout.addWidget(self.group_scroll, 1)

        if self._blocks and self._group_buttons:
            self._select_group_block(self._blocks[0], self._group_buttons[0])

        self.ok_button = QtWidgets.QPushButton("OK")
        self.ok_button.setToolTip("選択した官能基をビルディングブロックとして使用します。")
        self.ok_button.clicked.connect(self.activate_selected_block)
        ok_row = QtWidgets.QHBoxLayout()
        ok_row.addStretch(1)
        ok_row.addWidget(self.ok_button)
        layout.addLayout(ok_row)

    def _set_selected_group_button(self, selected_button: Optional[QtWidgets.QToolButton]) -> None:
        for button in self._group_buttons:
            button.setChecked(button is selected_button)

    def _clear_group_block_selection(self) -> None:
        self._selected_block = None
        self._set_selected_group_button(None)

    def _select_group_block(self, block: BuildingBlock, selected_button: QtWidgets.QToolButton, *, emit: bool = True) -> None:
        self._selected_block = block
        self._set_selected_group_button(selected_button)
        if emit:
            self.blockSelected.emit(block)

    def sync_displayed_block(self, block: Optional[BuildingBlock]) -> None:
        if block is None or block.source != "functional_groups":
            self._clear_group_block_selection()
            return
        for candidate, button in self._group_button_blocks.values():
            if candidate.source == block.source and candidate.block_id == block.block_id:
                self._select_group_block(candidate, button, emit=False)
                return
        self._clear_group_block_selection()

    def _activate_group_block(self, block: BuildingBlock, button: QtWidgets.QToolButton) -> None:
        self._select_group_block(block, button)
        self.blockActivated.emit(block)

    def activate_selected_block(self) -> None:
        if self._selected_block is not None:
            self.blockActivated.emit(self._selected_block)

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if event.type() == QtCore.QEvent.Type.MouseButtonDblClick:
            candidate = self._group_button_blocks.get(id(watched))
            if candidate is not None:
                block, button = candidate
                mouse_event = event if isinstance(event, QtGui.QMouseEvent) else None
                if mouse_event is None or mouse_event.button() == QtCore.Qt.MouseButton.LeftButton:
                    self._select_group_block(block, button)
                    self.blockActivated.emit(block)
                    return True
        return super().eventFilter(watched, event)

    def selected_block(self) -> Optional[BuildingBlock]:
        return self._selected_block


class FunctionalGroupDialog(QtWidgets.QDialog):
    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.setWindowTitle("官能基")
        self.resize(820, 620)
        layout = QtWidgets.QVBoxLayout(self)
        self.selector = FunctionalGroupSelector(self)
        layout.addWidget(self.selector)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText("キャンセル")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.selector.blockActivated.connect(self._accept_block)

    def _accept_block(self, _block: BuildingBlock) -> None:
        self.accept()

    def selected_block(self) -> Optional[BuildingBlock]:
        return self.selector.selected_block()


class StructureBuilderDialog(QtWidgets.QDialog):
    """Structure builder window backed by external functional-group/element configs."""

    blockSelected = QtCore.Signal(object)
    applyRequested = QtCore.Signal(object)
    toolActionRequested = QtCore.Signal(str)
    undoRequested = QtCore.Signal()
    redoRequested = QtCore.Signal()

    _session_initialized: bool = False
    _session_block_source: Optional[str] = None
    _session_block_id: Optional[str] = None
    _session_selected_atom_index: int = 0
    _session_leaving_hydrogen_index: Optional[int] = None
    _session_pending_leaving_hydrogen_index: Optional[int] = None
    _session_active_tool: Optional[str] = None
    _session_builder_state: Optional[BuilderState] = None

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None, *, template_path: Optional[str] = None) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.setWindowTitle("構造ビルダー")
        self.template_path = str(resolve_builder_template_path(template_path))
        self.resize(840, 640)

        self.functional_blocks = load_functional_group_blocks(self.template_path)
        if self.functional_blocks:
            self.current_block = self.functional_blocks[0]
        else:
            self.current_block = _fallback_blocks()[0]
        self.selected_atom_index = int(self.current_block.central_atom_index)
        self.leaving_hydrogen_index = self.current_block.leaving_hydrogen_index
        self.pending_leaving_hydrogen_index: Optional[int] = None
        self._active_tool: Optional[str] = None
        self.builder_state = BuilderState.from_block(
            self.current_block,
            selected_atom_index=self.selected_atom_index,
            leaving_hydrogen_index=self.leaving_hydrogen_index,
            pending_leaving_hydrogen_index=self.pending_leaving_hydrogen_index,
            active_tool=self._active_tool,
        )
        self._updating_preview = False

        # Do not register additional QAction/QShortcut objects for Ctrl+Z/Ctrl+Y here.
        # MainWindow owns the actual undo/redo commands, and this dialog forwards
        # key presses through eventFilter/keyPressEvent while it is active.
        # Registering ApplicationShortcut objects in both windows can make Qt's
        # shortcut map ambiguous on Windows.

        app = QtWidgets.QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

        layout = QtWidgets.QVBoxLayout(self)

        intro = QtWidgets.QLabel(
            "周期表または官能基から構造を選び、ビルダー内で接続原子を1つ選択してください。"
            "構築モードでメイン分子中の原子をクリックすると、クリック原子を接続原子で置換して構造を付け足します。"
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.tabs = QtWidgets.QTabWidget(self)
        layout.addWidget(self.tabs, 1)

        self.building_block_tab = QtWidgets.QWidget()
        building_layout = QtWidgets.QVBoxLayout(self.building_block_tab)
        building_layout.setContentsMargins(6, 6, 6, 6)
        building_layout.setSpacing(6)

        edit_row = QtWidgets.QHBoxLayout()
        edit_hint = QtWidgets.QLabel("編集ツール:")
        edit_hint.setStyleSheet("color: #555;")
        edit_row.addWidget(edit_hint)

        def make_edit_tool_button(text: str, icon_id: str, tooltip: str) -> QtWidgets.QToolButton:
            button = QtWidgets.QToolButton()
            button.setText(text)
            button.setToolTip(tooltip)
            button.setAccessibleName(text)
            button.setIcon(load_icon(icon_id, app=QtWidgets.QApplication.instance()))
            button.setIconSize(QtCore.QSize(22, 22))
            button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setCheckable(True)
            button.setStyleSheet(
                "QToolButton { border: 1px solid #888; border-radius: 4px; padding: 4px; }"
                "QToolButton:hover { border: 2px solid #0078d7; }"
                "QToolButton:checked { border: 3px solid #00aa44; background: #ecfff0; font-weight: bold; }"
            )
            return button

        self.delete_atom_button = make_edit_tool_button("原子削除", "atom_delete", "選択またはクリックした原子を削除します。")
        self.add_hydrogen_button = make_edit_tool_button("価数アップ", "valence_up", "選択またはクリックした原子へ末端水素を追加します。")
        self.remove_hydrogen_button = make_edit_tool_button("価数ダウン", "valence_down", "選択またはクリックした原子から末端水素を削除します。")
        self.delete_atom_button.clicked.connect(lambda: self.toggle_edit_tool("delete_atom"))
        self.add_hydrogen_button.clicked.connect(lambda: self.toggle_edit_tool("add_hydrogen"))
        self.remove_hydrogen_button.clicked.connect(lambda: self.toggle_edit_tool("remove_hydrogen"))
        edit_row.addWidget(self.delete_atom_button)
        edit_row.addWidget(self.add_hydrogen_button)
        edit_row.addWidget(self.remove_hydrogen_button)
        edit_row.addStretch(1)
        building_layout.addLayout(edit_row)

        self.preview_view = VTKMoleculeView(self)
        self.preview_view.setMinimumHeight(300)
        self.preview_view.display_mode = "Ball-and-stick"
        self.preview_view.atom_label_mode = "none"
        self.preview_view.allow_double_click_component_selection = False
        self.preview_view.allow_double_click_clear_selection = False
        self.preview_view.double_click_clear_anywhere = False
        self.preview_view.set_axes_visible(False)
        self.preview_view.atom_click_edit_callback = self._handle_preview_atom_click
        self.preview_view.selection_changed.connect(self._on_preview_selection_changed)
        building_layout.addWidget(self.preview_view, 1)

        # Compatibility handle retained for extensions, but the explanatory
        # footer is intentionally not shown in the building-block tab.
        self.status_label = QtWidgets.QLabel(self.building_block_tab)
        self.status_label.setObjectName("builder_hidden_status_label")
        self.status_label.clear()
        self.status_label.hide()
        self.tabs.addTab(self.building_block_tab, "ビルディングブロック")

        self.periodic_selector = PeriodicGeometrySelector(self)
        self.periodic_selector.blockSelected.connect(self._select_tab_block_without_switching_tabs)
        self.periodic_selector.blockActivated.connect(self._activate_tab_selected_block)
        self.tabs.addTab(self.periodic_selector, "周期表")

        self.functional_group_selector = FunctionalGroupSelector(self, template_path=self.template_path)
        self.functional_group_selector.blockSelected.connect(self._select_tab_block_without_switching_tabs)
        self.functional_group_selector.blockActivated.connect(self._activate_tab_selected_block)
        self.tabs.addTab(self.functional_group_selector, "官能基")
        self.tabs.currentChanged.connect(self._on_builder_tab_changed)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._restore_session_state()
        self._sync_selector_selection_to_current_block()
        self._update_preview(reset_camera=True)
        self.set_active_tool(self._active_tool, emit=False)

    def _sync_selector_selection_to_current_block(self) -> None:
        self.periodic_selector.sync_displayed_block(self.current_block)
        self.functional_group_selector.sync_displayed_block(self.current_block)

    def _on_builder_tab_changed(self, _index: int) -> None:
        self._sync_selector_selection_to_current_block()

    def _select_tab_block_without_switching_tabs(self, block: BuildingBlock) -> None:
        if block is None or block is self.current_block:
            return
        self._set_current_block(block, switch_to_block_tab=False)

    def _activate_tab_selected_block(self, block: BuildingBlock) -> None:
        if block is None:
            return
        # Selectors emit blockSelected immediately before blockActivated. Avoid
        # rebuilding the VTK preview twice for one click; activation still
        # switches to the building-block tab as requested.
        if block is self.current_block:
            self.tabs.setCurrentWidget(self.building_block_tab)
            return
        self._set_current_block(block, switch_to_block_tab=True)

    def _source_tool_for_block(self, block: BuildingBlock) -> str:
        return tool_for_block_source(block.source)

    def _state_from_current_selection(self, *, initialized: bool = True) -> BuilderState:
        return BuilderState.from_block(
            self.current_block,
            selected_atom_index=self.selected_atom_index,
            leaving_hydrogen_index=self.leaving_hydrogen_index,
            pending_leaving_hydrogen_index=self.pending_leaving_hydrogen_index,
            active_tool=self._active_tool,
            initialized=initialized,
        )

    def _find_session_block(self) -> Optional[BuildingBlock]:
        session_state = self.__class__._session_builder_state
        if session_state is not None:
            source = session_state.selected_block.source
            block_id = session_state.selected_block.block_id
        else:
            source = self.__class__._session_block_source
            block_id = self.__class__._session_block_id
        if not source or not block_id:
            return None

        if source == "functional_groups":
            for block in self.functional_blocks:
                if block.block_id == block_id:
                    return block
            return None

        if source == "periodic_table":
            element_blocks = ensure_all_element_geometry_blocks(load_element_geometry_blocks())
            for blocks in element_blocks.values():
                for block in blocks:
                    if block.block_id == block_id:
                        return block
        return None

    def _restore_session_state(self) -> None:
        session_state = self.__class__._session_builder_state
        block = self._find_session_block()
        if block is not None:
            self.current_block = block
            saved_atom_index = (
                session_state.selected_atom_index
                if session_state is not None
                else self.__class__._session_selected_atom_index
            )
            self.selected_atom_index = max(0, min(int(saved_atom_index), len(block.atoms) - 1))
            self.leaving_hydrogen_index = (
                session_state.leaving_hydrogen_index
                if session_state is not None
                else self.__class__._session_leaving_hydrogen_index
            )
            self.pending_leaving_hydrogen_index = (
                session_state.pending_leaving_hydrogen_index
                if session_state is not None
                else self.__class__._session_pending_leaving_hydrogen_index
            )
        else:
            self.selected_atom_index = max(
                0,
                min(int(self.selected_atom_index), len(self.current_block.atoms) - 1),
            )
            self.leaving_hydrogen_index = self.current_block.leaving_hydrogen_index
            self.pending_leaving_hydrogen_index = None

        if session_state is not None and session_state.initialized:
            self._active_tool = session_state.active_tool
        elif self.__class__._session_initialized:
            self._active_tool = sanitize_builder_tool(self.__class__._session_active_tool)
        else:
            self._active_tool = self._source_tool_for_block(self.current_block)
        self.builder_state = self._state_from_current_selection(initialized=True)

    def _remember_session_state(self) -> None:
        self.builder_state = self._state_from_current_selection(initialized=True)
        self.__class__._session_builder_state = self.builder_state
        # Keep the legacy class attributes in sync for external tests and any
        # older code that still reads them during the refactoring transition.
        self.__class__._session_initialized = True
        self.__class__._session_block_source = self.builder_state.selected_block.source
        self.__class__._session_block_id = self.builder_state.selected_block.block_id
        self.__class__._session_selected_atom_index = int(self.builder_state.selected_atom_index)
        self.__class__._session_leaving_hydrogen_index = self.builder_state.leaving_hydrogen_index
        self.__class__._session_pending_leaving_hydrogen_index = self.builder_state.pending_leaving_hydrogen_index
        self.__class__._session_active_tool = self.builder_state.active_tool

    def set_active_tool(self, tool: Optional[str], emit: bool = False) -> None:
        tool = sanitize_builder_tool(tool)
        self._active_tool = tool
        mapping = {
            "delete_atom": self.delete_atom_button,
            "add_hydrogen": self.add_hydrogen_button,
            "remove_hydrogen": self.remove_hydrogen_button,
        }
        for key, button in mapping.items():
            button.blockSignals(True)
            button.setChecked(key == tool)
            button.blockSignals(False)

        if tool in {"delete_atom", "add_hydrogen", "remove_hydrogen"}:
            self.preview_view.selected_atoms = []
            self.preview_view.secondary_selected_atoms = []
            self.preview_view.refresh_scene(reset_camera=False)
        else:
            self._ensure_single_preview_selection()
            self.preview_view.refresh_scene(reset_camera=False)

        self._remember_session_state()

        if emit:
            if tool in {"delete_atom", "add_hydrogen", "remove_hydrogen"}:
                self.toolActionRequested.emit(tool)
            else:
                self.toolActionRequested.emit("")


    def toggle_edit_tool(self, tool: str) -> None:
        if self._active_tool == tool:
            self.set_active_tool(None, emit=True)
        else:
            self.set_active_tool(tool, emit=True)

    def _set_current_block(self, block: BuildingBlock, *, switch_to_block_tab: bool = False) -> None:
        self.current_block = block
        self.selected_atom_index = int(block.central_atom_index)
        self.leaving_hydrogen_index = block.leaving_hydrogen_index
        self.pending_leaving_hydrogen_index = None
        self.builder_state = self.builder_state.with_block(block)
        source_tool = self._source_tool_for_block(block)
        self._sync_selector_selection_to_current_block()
        self._update_preview(reset_camera=True)
        self.set_active_tool(source_tool, emit=True)
        self._remember_session_state()
        self.blockSelected.emit(block)
        if switch_to_block_tab:
            self.tabs.setCurrentWidget(self.building_block_tab)

    def _source_tool_for_current_block(self) -> str:
        return self._source_tool_for_block(self.current_block)

    def open_periodic_table(self) -> None:
        self._sync_selector_selection_to_current_block()
        self.tabs.setCurrentWidget(self.periodic_selector)

    def open_functional_groups(self) -> None:
        self._sync_selector_selection_to_current_block()
        self.tabs.setCurrentWidget(self.functional_group_selector)

    def _handle_preview_atom_click(self, atom_index: int) -> bool:
        index = int(atom_index)
        if not (0 <= index < len(self.current_block.atoms)):
            return True

        next_state, _action = self.builder_state.with_preview_atom_click(self.current_block, index)
        self.builder_state = next_state
        self.selected_atom_index = int(next_state.selected_atom_index)
        self.leaving_hydrogen_index = next_state.leaving_hydrogen_index
        self.pending_leaving_hydrogen_index = next_state.pending_leaving_hydrogen_index
        if self._active_tool is None or self._active_tool in {"delete_atom", "add_hydrogen", "remove_hydrogen"}:
            self.set_active_tool(self._source_tool_for_current_block(), emit=True)
        self._ensure_single_preview_selection()
        self._update_preview(reset_camera=False)
        self._remember_session_state()
        return True

    def _ensure_single_preview_selection(self) -> None:
        if self._active_tool is None or self._active_tool in {"delete_atom", "add_hydrogen", "remove_hydrogen"}:
            self.preview_view.selected_atoms = []
            self.preview_view.secondary_selected_atoms = []
            return
        if not self.current_block.atoms:
            self.selected_atom_index = 0
            self.leaving_hydrogen_index = None
            self.pending_leaving_hydrogen_index = None
            self.preview_view.selected_atoms = []
            self.preview_view.secondary_selected_atoms = []
            return
        self.selected_atom_index = max(0, min(int(self.selected_atom_index), len(self.current_block.atoms) - 1))
        self.builder_state = BuilderState.from_block(
            self.current_block,
            selected_atom_index=self.selected_atom_index,
            leaving_hydrogen_index=self.leaving_hydrogen_index,
            pending_leaving_hydrogen_index=self.pending_leaving_hydrogen_index,
            active_tool=self._active_tool,
            initialized=True,
        )
        self.preview_view.selected_atoms = [int(self.selected_atom_index)]
        leaving = self.selected_leaving_hydrogen(validate_pair=True)
        if leaving == self.selected_atom_index:
            leaving = None
        self.preview_view.secondary_selected_atoms = [leaving] if leaving is not None else []

    def _update_preview(self, reset_camera: bool = False) -> None:
        block = self.current_block
        mol = molecule_from_block(block)
        self._updating_preview = True
        try:
            self.preview_view.set_molecule(mol, reset_camera=reset_camera)
            self._ensure_single_preview_selection()
            self.preview_view.refresh_scene(reset_camera=False)
            self._ensure_single_preview_selection()
        finally:
            self._updating_preview = False
        self.status_label.clear()
        self.status_label.hide()

    def _on_preview_selection_changed(self) -> None:
        if self._updating_preview:
            return
        if self._active_tool in {"periodic_table", "functional_groups"}:
            # Builder selection is semantic: exactly one green atom and at
            # most one directly bonded red leaving hydrogen.  Never inherit
            # the general viewport's additive/component selection behavior.
            self._ensure_single_preview_selection()
            self.preview_view.refresh_selection(
                render=True,
                emit=False,
                source="builder_enforce_single_selection",
            )

    def active_tool(self) -> Optional[str]:
        return self._active_tool

    def selected_block(self) -> BuildingBlock:
        return self.current_block

    def selected_atom(self) -> int:
        self._ensure_single_preview_selection()
        return int(self.selected_atom_index)

    def selected_leaving_hydrogen(self, *, validate_pair: bool = True) -> Optional[int]:
        index = self.leaving_hydrogen_index
        if index is None or not (0 <= int(index) < len(self.current_block.atoms)):
            return None
        index = int(index)
        if self.current_block.atoms[index].symbol.upper() != "H":
            return None
        if not validate_pair:
            return index
        neighbors = _block_neighbor_indices(self.current_block, self.selected_atom_index)
        return index if index in neighbors and len(_block_neighbor_indices(self.current_block, index)) == 1 else None

    def _is_shortcut_key_event(self, event: QtCore.QEvent) -> bool:
        return event.type() in {QtCore.QEvent.Type.KeyPress, QtCore.QEvent.Type.ShortcutOverride}

    def _is_redo_key_event(self, event: QtCore.QEvent) -> bool:
        if not self._is_shortcut_key_event(event):
            return False
        key_event = event
        if key_event.matches(QtGui.QKeySequence.StandardKey.Redo):
            return True
        modifiers = key_event.modifiers()
        has_ctrl = bool(modifiers & QtCore.Qt.KeyboardModifier.ControlModifier)
        has_shift = bool(modifiers & QtCore.Qt.KeyboardModifier.ShiftModifier)
        if has_ctrl and key_event.key() == QtCore.Qt.Key.Key_Y:
            return True
        if has_ctrl and has_shift and key_event.key() == QtCore.Qt.Key.Key_Z:
            return True
        return False

    def _is_undo_key_event(self, event: QtCore.QEvent) -> bool:
        if not self._is_shortcut_key_event(event):
            return False
        return event.matches(QtGui.QKeySequence.StandardKey.Undo)

    def _safe_parent(self, obj: QtCore.QObject) -> Optional[QtCore.QObject]:
        try:
            return obj.parent()
        except RuntimeError:
            return None

    def _object_is_in_builder(self, obj: Optional[QtCore.QObject]) -> bool:
        if obj is None:
            return False
        if obj is self:
            return True
        if isinstance(obj, QtWidgets.QWidget):
            try:
                return bool(self.isAncestorOf(obj))
            except RuntimeError:
                return False
        parent = self._safe_parent(obj)
        while parent is not None:
            if parent is self:
                return True
            if isinstance(parent, QtWidgets.QWidget):
                try:
                    if self.isAncestorOf(parent):
                        return True
                except RuntimeError:
                    return False
            parent = self._safe_parent(parent)
        return False

    def _builder_shortcut_context_active(self, watched: Optional[QtCore.QObject]) -> bool:
        if not self.isVisible():
            return False
        if self._object_is_in_builder(watched):
            return True
        app = QtWidgets.QApplication.instance()
        if app is None:
            return self.isActiveWindow()
        if self._object_is_in_builder(app.focusWidget()):
            return True
        if self._object_is_in_builder(app.activeWindow()):
            return True
        return self.isActiveWindow()

    def _focused_widget_keeps_text_undo(self) -> bool:
        app = QtWidgets.QApplication.instance()
        focus = app.focusWidget() if app is not None else None
        text_widgets = (
            QtWidgets.QLineEdit,
            QtWidgets.QPlainTextEdit,
            QtWidgets.QTextEdit,
            QtWidgets.QAbstractSpinBox,
        )
        return bool(isinstance(focus, text_widgets) and self._object_is_in_builder(focus))

    def _forward_undo_redo_shortcut(self, event: QtCore.QEvent) -> bool:
        if self._focused_widget_keeps_text_undo():
            return False
        if self._is_redo_key_event(event):
            if event.type() == QtCore.QEvent.Type.ShortcutOverride:
                event.accept()
                return False
            self.redoRequested.emit()
            event.accept()
            return True
        if self._is_undo_key_event(event):
            if event.type() == QtCore.QEvent.Type.ShortcutOverride:
                event.accept()
                return False
            self.undoRequested.emit()
            event.accept()
            return True
        return False

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        # QVTKRenderWindowInteractor and native child windows may receive the
        # key event while QDialog.isActiveWindow() is false.  Treat any event
        # delivered inside the builder subtree as part of the builder shortcut
        # scope so Ctrl+Z/Ctrl+Y keep working during preview and tool editing.
        if self._is_shortcut_key_event(event) and self._builder_shortcut_context_active(watched):
            if self._forward_undo_redo_shortcut(event):
                return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        if self._forward_undo_redo_shortcut(event):
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: ANN001
        self._remember_session_state()
        app = QtWidgets.QApplication.instance()
        if app is not None:
            try:
                app.removeEventFilter(self)
            except Exception:
                pass
        try:
            self.preview_view.shutdown_vtk()
        except Exception:
            pass
        super().closeEvent(event)

    def done(self, result: int) -> None:
        self._remember_session_state()
        app = QtWidgets.QApplication.instance()
        if app is not None:
            try:
                app.removeEventFilter(self)
            except Exception:
                pass
        try:
            self.preview_view.shutdown_vtk()
        except Exception:
            pass
        super().done(result)




# Attachment/valence helper functions remain import-compatible from this module,
# but their implementation is split out so StructureBuilderDialog can stay small.
from molecule_editor.gui.builder.attachment_legacy import (  # noqa: E402,F401
    AttachmentHydrogenPlan,
    _best_geometry_rotation,
    _block_attached_components,
    _block_bond_order_sum,
    _block_growth_vector,
    _block_neighbor_indices,
    _block_non_terminal_h_valence,
    _block_terminal_hydrogens,
    _build_attachment_h_plan,
    _canonical_valence_directions,
    _clash_score,
    _hydrogen_directions,
    _main_connection_vectors,
    _main_target_terminal_hydrogens,
    _molecule_bond_order_sum,
    _orthonormal_basis,
    _protected_main_valence,
    _remove_atoms_preserving_index,
    _rotate_about_axis,
    _rotation_matrix_from_vectors,
    _safe_unit,
    _single_neighbor_hydrogens,
    _target_center_for_attachment,
    _terminal_hydrogen_neighbors,
    _vdw_radius,
    _wahba_rotation,
    _bond_neighbors,
    _bond_neighbors_with_order,
    _axis_angle_matrix,
    _optimize_axis_rotation,
    add_hydrogen_to_atom,
    apply_building_block_to_atom,
    relayout_terminal_hydrogens,
    remove_hydrogen_from_atom,
    terminal_hydrogen_to_remove,
)
