from __future__ import annotations

from typing import Any, Dict, List, Sequence

import numpy as np

from molecule_editor.config.constants import CRYSTAL_VIEW_LABELS, MAX_ATOMS
from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.crystal.display_cache import clone_cached_display_molecule, display_cache_dict, display_cache_key
from molecule_editor.crystal.models import CrystalAtomInstance, CrystalStructure
from molecule_editor.crystal.spacegroup_symmetry import display_symmetry_code_formatter
from molecule_editor.crystal.display_connectivity import (
    _identity_symop_index,
    component_colors,
    connected_components,
    infer_initial_display_bonds,
)

INITIAL_CIF_BOND_PERCEPTION_LIMIT = 400


def _initial_asymmetric_instances(crystal: CrystalStructure) -> List[CrystalAtomInstance]:
    identity_idx = _identity_symop_index(crystal)
    instances: List[CrystalAtomInstance] = []
    for i, site in enumerate(crystal.sites_asym):
        frac = np.asarray(site.frac, dtype=np.float64)
        instances.append(
            CrystalAtomInstance(
                site_index=i,
                symop_index=identity_idx,
                cell_shift=(0, 0, 0),
                frac=frac,
                cart=crystal.cell.frac_to_cartesian(frac),
                element=site.element,
                label=site.label,
                occupancy=site.occupancy,
                disorder_assembly=site.disorder_assembly,
                disorder_group=site.disorder_group,
                uiso=site.uiso,
                uij=site.uij,
            )
        )
    return instances


def _instance_metadata_records(crystal: CrystalStructure, instances: Sequence[CrystalAtomInstance], components: Sequence[int]) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    format_symmetry_code = display_symmetry_code_formatter(crystal)
    for i, inst in enumerate(instances):
        sym_text = ""
        if 0 <= int(inst.symop_index) < len(crystal.symmetry_ops):
            sym_text = str(crystal.symmetry_ops[int(inst.symop_index)].text)
        records.append(
            {
                "site_index": int(inst.site_index),
                "symop_index": int(inst.symop_index),
                "symop_text": sym_text,
                "symmetry_code": format_symmetry_code(inst.symop_index, inst.cell_shift),
                "cell_shift": tuple(inst.cell_shift),
                "display_cell_shift": tuple(inst.cell_shift),
                "frac": [float(v) for v in np.asarray(inst.frac, dtype=np.float64)],
                "cart": [float(v) for v in np.asarray(inst.cart, dtype=np.float64)],
                "label": inst.label,
                "occupancy": float(inst.occupancy),
                "disorder_assembly": inst.disorder_assembly,
                "disorder_group": inst.disorder_group,
                "disorder_assembly_shift": tuple(inst.cell_shift if inst.disorder_assembly_shift is None else inst.disorder_assembly_shift),
                "uiso": None if inst.uiso is None else float(inst.uiso),
                "uij": None if inst.uij is None else np.asarray(inst.uij, dtype=np.float64).tolist(),
                "component_id": int(components[i]) if i < len(components) else -1,
            }
        )
    return records


def build_initial_cif_display_molecule(crystal: CrystalStructure, *, color_by_molecule: bool = False) -> Molecule:
    """Build the lightweight initial ASU molecule used while opening CIF files."""
    key = display_cache_key("initial", "asymmetric", color_by_molecule=bool(color_by_molecule))
    cache = display_cache_dict(crystal)
    cached = cache.get(key)
    if isinstance(cached, Molecule):
        out = clone_cached_display_molecule(cached, cache_hit=True)
        out.metadata["crystal_display_cache_key"] = key
        out.metadata["crystal_display_cache_kind"] = "initial_asymmetric"
        return out

    instances = _initial_asymmetric_instances(crystal)
    if len(instances) > MAX_ATOMS:
        raise ValueError(f"表示対象が {len(instances):,} 原子になりました。現在の上限は {MAX_ATOMS:,} 原子です。表示範囲を小さくしてください。")
    atoms = [Atom(inst.element, float(inst.cart[0]), float(inst.cart[1]), float(inst.cart[2])) for inst in instances]
    bond_deferred = len(instances) > INITIAL_CIF_BOND_PERCEPTION_LIMIT
    bonds = [] if bond_deferred else infer_initial_display_bonds(instances, crystal=crystal)
    components = connected_components(len(atoms), bonds) if bonds else list(range(len(atoms)))
    cell_ranges = ((0, 1), (0, 1), (0, 1))
    label = CRYSTAL_VIEW_LABELS.get("asymmetric", "asymmetric")
    metadata: Dict[str, Any] = {
        "tree_kind": "crystal",
        "crystal_view": True,
        "crystal_display_mode": "asymmetric",
        "crystal_display_label": label,
        "crystal_structure": crystal,
        "crystal_unit_cell": crystal.cell.as_metadata(),
        "crystal_cell_ranges": cell_ranges,
        "crystal_summary": crystal.summary_dict(),
        "crystal_instances": _instance_metadata_records(crystal, instances, components),
        "crystal_component_ids": list(components),
        "crystal_component_count": (max(components) + 1) if components else 0,
        "crystal_color_by_molecule": bool(color_by_molecule),
        "cif_initial_display_light": True,
        "crystal_initial_bonds_deferred": bool(bond_deferred),
        "crystal_display_cache_key": key,
        "crystal_display_cache_kind": "initial_asymmetric",
        "crystal_display_cache_hit": False,
    }
    try:
        from molecule_editor.crystal.disorder_adp_ui import disorder_adp_roundtrip_metadata, build_disorder_component_options

        metadata["cif_roundtrip_metadata"] = disorder_adp_roundtrip_metadata(crystal)
        if len(crystal.sites_asym) <= INITIAL_CIF_BOND_PERCEPTION_LIMIT:
            metadata["crystal_disorder_components"] = [component.__dict__.copy() for component in build_disorder_component_options(crystal.sites_asym)]
        else:
            metadata["crystal_disorder_components"] = []
            metadata["crystal_disorder_components_deferred"] = True
    except Exception:
        if len(crystal.sites_asym) > INITIAL_CIF_BOND_PERCEPTION_LIMIT:
            metadata["crystal_disorder_components"] = []
            metadata["crystal_disorder_components_deferred"] = True
    mol = Molecule(
        name=f"{crystal.name} - {label}",
        path=crystal.path,
        atoms=atoms,
        bonds=bonds,
        source_format="cif",
        read_only=True,
        comment=label,
        metadata=metadata,
    )
    if color_by_molecule:
        mol.metadata["atom_colors_u8"] = component_colors(components)
    annotate_document_kind(mol, DocumentKind.CRYSTAL)
    cache[key] = clone_cached_display_molecule(mol, cache_hit=False)
    return mol
