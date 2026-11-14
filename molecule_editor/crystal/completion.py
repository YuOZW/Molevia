from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from molecule_editor.config.constants import MAX_ATOMS
from molecule_editor.core.models import Bond
from molecule_editor.crystal.models import CrystalAtomInstance, CrystalStructure
from molecule_editor.crystal.seed_anchor import normalized_shift, seed_indices_from_records


def fallback_asymmetric_instance(crystal: CrystalStructure, site_idx: int) -> Optional[CrystalAtomInstance]:
    try:
        if not (0 <= int(site_idx) < len(crystal.sites_asym)):
            return None
        from molecule_editor.crystal import packing as p

        site = crystal.sites_asym[int(site_idx)]
        identity_idx = p._identity_symop_index(crystal)
        frac = np.asarray(site.frac, dtype=np.float64)
        return CrystalAtomInstance(
            int(site_idx), int(identity_idx), (0, 0, 0), frac,
            crystal.cell.frac_to_cartesian(frac), site.element, site.label,
            site.occupancy, site.disorder_assembly, site.disorder_group, site.uiso, site.uij,
        )
    except Exception:
        return None


def component_completion_analysis(
    crystal: CrystalStructure,
    seed_records: Sequence[Dict[str, Any]],
    *,
    padding: int = 2,
) -> tuple[List[CrystalAtomInstance], List[Bond], List[int], dict[int, List[int]], List[int], tuple[int, int, int], int]:
    """Expand once, perceive bonds once, then reuse components for completion."""
    if not seed_records:
        raise ValueError("分子全体表示の基準になる原子を選択してください。")
    from molecule_editor.crystal import packing as p

    center_shift = normalized_shift(seed_records[0].get("anchor_cell_shift", seed_records[0].get("cell_shift")))
    preferred_symop = int(seed_records[0].get("symop_index", p._identity_symop_index(crystal)))
    pad = max(1, int(padding))
    instances, _ranges = p._expanded_neighborhood_instances(
        crystal, padding=pad, center_shift=center_shift, preferred_symop_index=preferred_symop
    )
    if len(instances) > max(MAX_ATOMS * 3, 60000):
        raise ValueError(f"選択分子の探索候補が {len(instances):,} 原子になりました。表示範囲が大きすぎるため中止しました。")
    seed_indices = seed_indices_from_records(instances, seed_records)
    if not seed_indices:
        raise ValueError("選択原子に対応する結晶原子を展開構造内で特定できませんでした。")
    bonds = p.infer_display_bonds(instances, crystal=crystal, use_geom_bonds=(len(instances) <= 15000))
    components = p.connected_components(len(instances), bonds)
    comp_map = p._component_index_map(components)
    return instances, bonds, components, comp_map, seed_indices, center_shift, pad
