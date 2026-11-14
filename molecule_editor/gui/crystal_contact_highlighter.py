from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from molecule_editor.core.models import Molecule


_INTERACTION_COLORS: dict[str, tuple[int, int, int]] = {
    "hbond": (40, 110, 255),
    "short_contact": (240, 70, 40),
    "halogen_bond": (150, 55, 220),
    "pi_pi": (35, 160, 70),
    "ch_pi": (20, 170, 170),
    "custom_contact": (60, 60, 60),
    "motif": (255, 165, 0),
    "selected": (255, 210, 20),
}


@dataclass(frozen=True)
class ContactHighlightStyle:
    """Display-only style for a selected crystal contact.

    The renderer currently consumes ordinary interaction dictionaries for line
    overlays.  This style object keeps the richer Mercury-like highlight intent
    separate from the analysis record so a future renderer can use color, label,
    and width directly without changing the interaction analysis format.
    """

    color: tuple[int, int, int] = (255, 210, 20)
    width: float = 3.8
    dashed: bool = False
    show_label: bool = True


@dataclass(frozen=True)
class ContactLabelRecord:
    text: str
    atom_indices: tuple[int, ...]
    position: tuple[float, float, float] | None = None
    interaction_index: int = -1


@dataclass(frozen=True)
class ContactLegendRecord:
    kind: str
    label: str
    color: tuple[int, int, int]
    count: int = 0


@dataclass(frozen=True)
class ContactHighlightLayerState:
    show_selected: bool = True
    show_filtered: bool = False
    show_labels: bool = True
    max_labels: int = 64


@dataclass(frozen=True)
class ContactHighlightRecord:
    index: int
    interaction: dict[str, Any]
    atom_indices: tuple[int, ...]
    line: tuple[int, int] | None = None
    label: str = ""
    style: ContactHighlightStyle = field(default_factory=ContactHighlightStyle)

    def as_overlay_interaction(self) -> dict[str, Any]:
        """Return a renderer-compatible interaction dictionary."""
        data = dict(self.interaction)
        data["original_type"] = str(data.get("type", ""))
        data["type"] = "selected"
        data["label"] = self.label or str(data.get("label", ""))
        data["atoms"] = self.atom_indices
        if self.line is not None:
            data["line"] = self.line
        data["highlight"] = True
        data["highlight_color_u8"] = tuple(int(v) for v in self.style.color)
        data["highlight_width"] = float(self.style.width)
        data["highlight_dashed"] = bool(self.style.dashed)
        return data


@dataclass(frozen=True)
class ContactHighlightPlan:
    records: tuple[ContactHighlightRecord, ...]
    selected_atom_indices: tuple[int, ...]
    labels: tuple[ContactLabelRecord, ...] = ()
    legend: tuple[ContactLegendRecord, ...] = ()
    layer_state: ContactHighlightLayerState = field(default_factory=ContactHighlightLayerState)

    def overlay_interactions(self) -> list[dict[str, Any]]:
        if not self.layer_state.show_selected:
            return []
        return [record.as_overlay_interaction() for record in self.records]

    def summary_text(self) -> str:
        lines = ["選択した結晶接触", "=" * 32]
        lines.append(f"contacts: {len(self.records)}")
        lines.append("atoms: " + (", ".join(str(i + 1) for i in self.selected_atom_indices) or "—"))
        if self.legend:
            lines.append("legend: " + ", ".join(f"{rec.label}={rec.count}" for rec in self.legend))
        for record in self.records:
            line = "—" if record.line is None else f"{record.line[0] + 1}-{record.line[1] + 1}"
            lines.append(f"#{record.index + 1}: {record.interaction.get('type', '')} {line} {record.label}")
        if self.labels:
            lines.append(f"labels: {len(self.labels)}")
        return "\n".join(lines)


def _interaction_atom_indices(item: Mapping[str, Any]) -> tuple[int, ...]:
    out: list[int] = []
    for key in ("atoms", "line"):
        value = item.get(key)
        if isinstance(value, (list, tuple)):
            for v in value:
                try:
                    iv = int(v)
                except Exception:
                    continue
                if iv not in out:
                    out.append(iv)
    return tuple(out)


def _interaction_line(item: Mapping[str, Any]) -> tuple[int, int] | None:
    value = item.get("line")
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        try:
            return int(value[0]), int(value[1])
        except Exception:
            return None
    atoms = _interaction_atom_indices(item)
    if len(atoms) >= 2:
        return atoms[0], atoms[-1]
    return None


def style_for_interaction(kind: str, *, selected: bool = True) -> ContactHighlightStyle:
    color = _INTERACTION_COLORS.get("selected" if selected else kind, _INTERACTION_COLORS.get(kind, (255, 210, 20)))
    dashed = kind in {"hbond", "short_contact", "halogen_bond", "ch_pi"}
    return ContactHighlightStyle(color=color, width=4.0 if selected else 2.2, dashed=dashed, show_label=True)


def build_contact_highlight_plan(
    mol: Molecule | None,
    interactions: Sequence[Mapping[str, Any]],
    selected_rows: Sequence[int],
    *,
    layer_state: ContactHighlightLayerState | None = None,
) -> ContactHighlightPlan:
    """Build a renderer-neutral 3D highlight plan for selected contact rows."""
    state = layer_state or ContactHighlightLayerState()
    records: list[ContactHighlightRecord] = []
    selected_atoms: list[int] = []
    label_records: list[ContactLabelRecord] = []
    legend_counts: dict[str, int] = {}
    n_atoms = len(mol.atoms) if mol is not None else 0
    for raw_row in selected_rows:
        try:
            row = int(raw_row)
        except Exception:
            continue
        if row < 0 or row >= len(interactions):
            continue
        item = dict(interactions[row])
        atoms = tuple(i for i in _interaction_atom_indices(item) if n_atoms <= 0 or 0 <= i < n_atoms)
        for atom in atoms:
            if atom not in selected_atoms:
                selected_atoms.append(atom)
        kind = str(item.get("type", "selected"))
        legend_counts[kind] = legend_counts.get(kind, 0) + 1
        label = str(item.get("label", "")) or _default_contact_label(item)
        line = _interaction_line(item)
        records.append(
            ContactHighlightRecord(
                index=row,
                interaction=item,
                atom_indices=atoms,
                line=line,
                label=label,
                style=style_for_interaction(kind, selected=True),
            )
        )
        if state.show_labels and len(label_records) < int(state.max_labels):
            label_records.append(
                ContactLabelRecord(
                    text=label,
                    atom_indices=atoms,
                    position=_label_position(mol, atoms),
                    interaction_index=row,
                )
            )
    legend = tuple(
        ContactLegendRecord(kind=k, label=_legend_label(k), color=_INTERACTION_COLORS.get(k, (60, 60, 60)), count=v)
        for k, v in sorted(legend_counts.items())
    )
    return ContactHighlightPlan(tuple(records), tuple(selected_atoms), tuple(label_records), legend, state)


def _legend_label(kind: str) -> str:
    return {
        "hbond": "H-bond",
        "short_contact": "Short",
        "halogen_bond": "Halogen",
        "pi_pi": "π–π",
        "ch_pi": "C-H···π",
        "custom_contact": "Custom",
        "selected": "Selected",
    }.get(str(kind), str(kind) or "contact")


def _default_contact_label(item: Mapping[str, Any]) -> str:
    kind = _legend_label(str(item.get("type", "contact")))
    try:
        distance = float(item.get("distance"))
        return f"{kind} {distance:.2f} Å"
    except Exception:
        return kind


def _label_position(mol: Molecule | None, atoms: Sequence[int]) -> tuple[float, float, float] | None:
    if mol is None:
        return None
    pts = []
    for atom in atoms:
        try:
            if 0 <= int(atom) < len(mol.atoms):
                pts.append(mol.atoms[int(atom)].pos())
        except Exception:
            continue
    if not pts:
        return None
    return tuple(float(sum(p[i] for p in pts) / len(pts)) for i in range(3))


def build_contact_legend(interactions: Sequence[Mapping[str, Any]]) -> tuple[ContactLegendRecord, ...]:
    counts: dict[str, int] = {}
    for item in interactions:
        kind = str(item.get("type", "contact"))
        counts[kind] = counts.get(kind, 0) + 1
    return tuple(
        ContactLegendRecord(kind=k, label=_legend_label(k), color=_INTERACTION_COLORS.get(k, (60, 60, 60)), count=v)
        for k, v in sorted(counts.items())
    )


def highlighted_contacts_to_custom_contacts(plan: ContactHighlightPlan) -> list[dict[str, Any]]:
    """Compatibility helper for existing crystal line overlay rendering."""
    return plan.overlay_interactions()
