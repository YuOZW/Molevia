"""Resolve CIF hydrogen-bond reports against the current displayed atom images."""

from __future__ import annotations

from hashlib import sha256
import json

import numpy as np

from molecule_editor.core.models import Molecule
from molecule_editor.crystal.display_connectivity import (
    _nearby_positions,
    _position_key,
    _reported_site_position,
    _POSITION_TOLERANCE,
)
from molecule_editor.crystal.models import CrystalStructure


def _values(record) -> dict:
    return {
        "distance_dh": record.distance_dh, "distance_ha": record.distance_ha,
        "distance_da": record.distance_da, "angle_dha": record.angle_dha,
    }


def _angle(donor: np.ndarray, hydrogen: np.ndarray, acceptor: np.ndarray) -> float | None:
    first, second = donor - hydrogen, acceptor - hydrogen
    denominator = np.linalg.norm(first) * np.linalg.norm(second)
    if denominator <= 1e-12:
        return None
    return float(np.degrees(np.arccos(np.clip(np.dot(first, second) / denominator, -1, 1))))


def reported_hydrogen_bonds(mol: Molecule, *, options=None) -> list[dict]:
    """Return visible reports and retain unresolved source references separately.

    Reports are kept independently of geometric candidate cutoffs. Missing H
    coordinates leave the D-H-A angle undefined.
    """
    crystal = mol.metadata.get("crystal_structure")
    if not isinstance(crystal, CrystalStructure):
        return []
    if not crystal.geom_hbonds:
        mol.metadata["crystal_unresolved_reported_contacts"] = []
        return []
    from molecule_editor.core.parser_progress import check_parser_cancelled

    records = mol.metadata.get("crystal_instances") or []
    if len(records) != len(mol.atoms):
        return []
    by_label: dict[str, list[int]] = {}
    for index, site in enumerate(crystal.sites_asym):
        by_label.setdefault(site.label, []).append(index)
    absolute, periodic = {}, {}
    for index, record in enumerate(records):
        if options is not None and index % 256 == 0:
            check_parser_cancelled(options, phase="crystal_reported_contact_index", path=crystal.path)
        site = record.get("site_index")
        frac = np.asarray(record.get("frac"), dtype=float)
        if type(site) is not int or frac.shape != (3,) or not np.isfinite(frac).all():
            continue
        absolute.setdefault((site, _position_key(frac, periodic=False)), []).append(index)
        periodic.setdefault((site, _position_key(frac, periodic=True)), []).append(index)

    def exact(site: int, frac: np.ndarray) -> list[int]:
        return [index for index in _nearby_positions(absolute, site, frac, periodic=False)
                if np.allclose(records[index]["frac"], frac, atol=_POSITION_TOLERANCE, rtol=0)]

    output, unresolved = [], []
    seen = set()
    positions = np.asarray([atom.pos() for atom in mol.atoms], dtype=float)
    components = mol.metadata.get("crystal_component_ids") or []
    for report_index, report in enumerate(crystal.geom_hbonds):
        check_parser_cancelled(options, phase="crystal_reported_contacts", path=crystal.path)
        common = {
            "type": "hbond", "source": "cif_reported", "report_index": report_index,
            "label": f"CIF {report.donor}–{report.hydrogen}···{report.acceptor}",
            "reported_values": _values(report), "raw_tags": dict(report.raw_tags),
            "symmetry_code": report.site_symmetry_acceptor or ".",
        }
        donor_sites, acceptor_sites = by_label.get(report.donor, []), by_label.get(report.acceptor, [])
        if len(donor_sites) != 1 or len(acceptor_sites) != 1:
            unresolved.append({**common, "status": "unresolved_site", "reason": "Donor or acceptor label is absent or ambiguous.", "atoms": ()})
            continue
        donor_site, acceptor_site = donor_sites[0], acceptor_sites[0]
        donor = crystal.sites_asym[donor_site].frac
        acceptor = _reported_site_position(crystal, acceptor_site, report.site_symmetry_acceptor)
        if acceptor is None:
            unresolved.append({**common, "status": "unresolved_symmetry", "reason": "The CIF symmetry code could not be resolved.", "atoms": ()})
            continue
        hydrogen_sites = by_label.get(report.hydrogen, [])
        hydrogen_site = hydrogen_sites[0] if len(hydrogen_sites) == 1 else None
        for operation in crystal.symmetry_ops:
            transformed_donor = operation.apply(donor)
            transformed_acceptor = operation.apply(acceptor)
            for index, d in enumerate(_nearby_positions(periodic, donor_site, transformed_donor, periodic=True)):
                if options is not None and index % 256 == 0:
                    check_parser_cancelled(options, phase="crystal_reported_contact_images", path=crystal.path)
                shift = np.rint(np.asarray(records[d]["frac"]) - transformed_donor)
                if not np.allclose(records[d]["frac"], transformed_donor + shift, atol=_POSITION_TOLERANCE, rtol=0):
                    continue
                acceptors = exact(acceptor_site, transformed_acceptor + shift)
                hydrogens = exact(hydrogen_site, operation.apply(crystal.sites_asym[hydrogen_site].frac) + shift) if hydrogen_site is not None else []
                for a in acceptors:
                    if d == a:
                        continue
                    h = hydrogens[0] if len(hydrogens) == 1 else None
                    key = (report_index, d, h, a)
                    if key in seen:
                        continue
                    seen.add(key)
                    calculated = {"distance_da": float(np.linalg.norm(positions[d] - positions[a])), "distance_dh": None, "distance_ha": None, "angle_dha": None}
                    if h is not None:
                        calculated.update(distance_dh=float(np.linalg.norm(positions[d] - positions[h])), distance_ha=float(np.linalg.norm(positions[h] - positions[a])), angle_dha=_angle(positions[d], positions[h], positions[a]))
                    atom_indices = (d, a) if h is None else (d, h, a)
                    identities = [[records[i].get("site_index"), records[i].get("symop_index"), records[i].get("cell_shift")] for i in atom_indices]
                    identity = [crystal.metadata.get("cif_source_sha256"), crystal.metadata.get("data_block"), report_index, identities]
                    output.append({
                        **common, "status": "resolved" if h is not None else "hydrogen_coordinates_unavailable",
                        "contact_id": "cif:" + sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest(),
                        "atoms": atom_indices, "line": (d if h is None else h, a),
                        "distance": calculated["distance_da"] if h is None else calculated["distance_ha"],
                        "angle": calculated["angle_dha"], "recalculated_values": calculated,
                        "intermolecular": bool(len(components) == len(mol.atoms) and components[d] != components[a]),
                    })
    mol.metadata["crystal_unresolved_reported_contacts"] = unresolved
    return output
