from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Callable, Literal


CifDisorderMode = Literal["representative", "all"]
AutoBondOrderInferenceMode = Literal["off", "conservative"]


def normalize_auto_bond_order_inference_mode(value: object) -> AutoBondOrderInferenceMode:
    text = str(value or "conservative").strip().lower()
    aliases = {
        "none": "off",
        "disabled": "off",
        "disable": "off",
        "false": "off",
        "0": "off",
        "on": "conservative",
        "true": "conservative",
        "1": "conservative",
    }
    text = aliases.get(text, text)
    return text if text in {"off", "conservative"} else "conservative"


@dataclass(frozen=True)
class DocumentLoadOptions:
    """Options that control file-to-document loading.

    The defaults intentionally preserve Molevia's historical behavior.  The
    object is separate from GUI widgets so readers, background loaders, and
    future preferences can share one stable contract.
    """

    read_intermediate_geometries: bool = True
    infer_weak_bonds: bool = True
    preserve_pdb_residue_info: bool = True
    preserve_sdf_properties: bool = True
    preserve_mol2_atom_types: bool = True
    cif_disorder_mode: CifDisorderMode = "representative"
    cif_color_by_molecule: bool = False
    auto_bond_order_inference: AutoBondOrderInferenceMode = "conservative"
    parser_progress_callback: Callable[..., None] | None = field(default=None, repr=False, compare=False)
    parser_cancel_token: Any | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "cif_color_by_molecule", bool(self.cif_color_by_molecule))
        object.__setattr__(self, "auto_bond_order_inference", normalize_auto_bond_order_inference_mode(self.auto_bond_order_inference))

    def with_updates(self, **updates: object) -> "DocumentLoadOptions":
        """Return a copy with selected fields changed."""

        return replace(self, **updates)


def default_load_options() -> DocumentLoadOptions:
    return DocumentLoadOptions()


def coerce_load_options(options: DocumentLoadOptions | None) -> DocumentLoadOptions:
    return options if options is not None else default_load_options()
