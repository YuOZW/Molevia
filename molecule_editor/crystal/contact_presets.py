from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from molecule_editor.core.models import Molecule
from molecule_editor.crystal.contact_filters import ContactFilterOptions, filter_interactions
from molecule_editor.crystal.motifs import ContactGrowHistory, build_contact_grow_history


@dataclass(frozen=True)
class ContactPreset:
    """Editable Mercury-like contact-filter preset.

    The preset is intentionally lightweight.  It maps to existing
    ContactFilterOptions and stores a short description so GUI code can present
    safe defaults without hard-coding chemistry in widgets.
    """

    preset_id: str
    label: str
    interaction_types: tuple[str, ...] = ()
    max_distance: float | None = None
    min_angle: float | None = None
    elements: tuple[str, ...] = ()
    require_intermolecular: bool | None = True
    description: str = ""
    editable: bool = True

    def to_filter_options(self, *, text: str = "") -> ContactFilterOptions:
        return ContactFilterOptions(
            types=set(self.interaction_types) if self.interaction_types else set(),
            max_distance=self.max_distance,
            min_angle=self.min_angle,
            elements=set(self.elements) if self.elements else set(),
            require_intermolecular=self.require_intermolecular,
            text=text.strip(),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "preset_id": self.preset_id,
            "label": self.label,
            "interaction_types": list(self.interaction_types),
            "max_distance": self.max_distance,
            "min_angle": self.min_angle,
            "elements": list(self.elements),
            "require_intermolecular": self.require_intermolecular,
            "description": self.description,
            "editable": self.editable,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ContactPreset":
        return cls(
            preset_id=str(data.get("preset_id") or data.get("id") or "custom"),
            label=str(data.get("label") or data.get("preset_id") or "Custom"),
            interaction_types=tuple(str(x) for x in data.get("interaction_types", ()) if str(x)),
            max_distance=_optional_float(data.get("max_distance")),
            min_angle=_optional_float(data.get("min_angle")),
            elements=tuple(str(x) for x in data.get("elements", ()) if str(x)),
            require_intermolecular=_optional_bool(data.get("require_intermolecular")),
            description=str(data.get("description") or ""),
            editable=bool(data.get("editable", True)),
        )


def _optional_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except Exception:
        return None


def _optional_bool(value: Any) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y"}:
        return True
    if text in {"0", "false", "no", "n"}:
        return False
    return None


BUILTIN_CONTACT_PRESETS: tuple[ContactPreset, ...] = (
    ContactPreset(
        "hbond",
        "Hydrogen bonds",
        ("hbond",),
        max_distance=3.5,
        min_angle=120.0,
        require_intermolecular=True,
        description="Conservative intermolecular hydrogen-bond candidates.",
        editable=False,
    ),
    ContactPreset(
        "halogen",
        "Halogen bonds",
        ("halogen_bond",),
        max_distance=4.2,
        min_angle=130.0,
        elements=("Cl", "Br", "I", "F", "N", "O", "S"),
        require_intermolecular=True,
        description="Halogen-contact candidates and likely acceptor atoms.",
        editable=False,
    ),
    ContactPreset(
        "pi_pi",
        "π–π contacts",
        ("pi_pi",),
        max_distance=5.0,
        require_intermolecular=True,
        description="Ring-centroid contacts detected by the existing interaction analyzer.",
        editable=False,
    ),
    ContactPreset(
        "ch_pi",
        "C-H···π contacts",
        ("ch_pi",),
        max_distance=4.0,
        require_intermolecular=True,
        description="C-H···π contacts detected by the existing interaction analyzer.",
        editable=False,
    ),
    ContactPreset(
        "short_contact",
        "Short contacts",
        ("short_contact",),
        max_distance=3.2,
        require_intermolecular=True,
        description="Non-bonded short contacts. Treat as a review list, not as a final assignment.",
        editable=False,
    ),
    ContactPreset(
        "all_inter",
        "All intermolecular contacts",
        (),
        max_distance=8.0,
        require_intermolecular=True,
        description="All currently detected intermolecular contacts within the selected distance limit.",
        editable=False,
    ),
)


def builtin_contact_presets() -> list[ContactPreset]:
    return list(BUILTIN_CONTACT_PRESETS)


def contact_preset_by_id(preset_id: str) -> ContactPreset:
    key = str(preset_id).strip()
    for preset in BUILTIN_CONTACT_PRESETS:
        if preset.preset_id == key:
            return preset
    raise KeyError(f"Unknown contact preset: {preset_id}")


@dataclass(frozen=True)
class ContactGrowPlan:
    preset_id: str
    seed_atoms: tuple[int, ...]
    generations: int
    filtered_contact_count: int
    history: ContactGrowHistory
    selected_atom_indices: tuple[int, ...]
    warnings: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "preset_id": self.preset_id,
            "seed_atoms": list(self.seed_atoms),
            "generations": self.generations,
            "filtered_contact_count": self.filtered_contact_count,
            "selected_atom_indices": list(self.selected_atom_indices),
            "warnings": list(self.warnings),
            "steps": [
                {
                    "generation": step.generation,
                    "components": list(step.components),
                    "atom_indices": list(step.atom_indices),
                    "interaction_count": step.interaction_count,
                }
                for step in self.history.steps
            ],
        }


def apply_contact_preset(
    interactions: Sequence[Mapping[str, Any]],
    preset: ContactPreset | str,
    mol: Molecule | None = None,
    *,
    text: str = "",
) -> list[dict[str, Any]]:
    if isinstance(preset, str):
        preset = contact_preset_by_id(preset)
    return filter_interactions(interactions, preset.to_filter_options(text=text), mol)


def build_contact_grow_plan(
    mol: Molecule,
    interactions: Sequence[Mapping[str, Any]],
    seed_atoms: Sequence[int],
    *,
    preset: ContactPreset | str = "all_inter",
    generations: int = 2,
    max_contacts: int = 5000,
) -> ContactGrowPlan:
    if isinstance(preset, str):
        preset_obj = contact_preset_by_id(preset)
    else:
        preset_obj = preset
    filtered = apply_contact_preset(interactions, preset_obj, mol)
    warnings: list[str] = []
    if len(filtered) > int(max_contacts):
        warnings.append(f"接触に基づく展開は {len(filtered)} 件の候補から {int(max_contacts)} 件に制限されました。")
        filtered = filtered[: int(max_contacts)]
    history = build_contact_grow_history(mol, filtered, seed_atoms, generations=int(generations))
    return ContactGrowPlan(
        preset_id=preset_obj.preset_id,
        seed_atoms=tuple(int(i) for i in seed_atoms),
        generations=int(generations),
        filtered_contact_count=len(filtered),
        history=history,
        selected_atom_indices=history.final_atom_indices(),
        warnings=tuple(warnings),
    )
