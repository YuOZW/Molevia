from __future__ import annotations

"""Shared topology and lazy frame storage for molecular trajectories.

The public application model remains ``Molecule``.  Stable trajectory frames can
therefore use this module without forcing GUI/export callers to learn a second
model: ``LazyFrameMolecule`` is a ``Molecule`` subclass that materializes normal
``Atom``/``Bond`` lists on first access.
"""

from copy import deepcopy
from dataclasses import dataclass, field, replace
from math import sqrt
from typing import Any, Iterable, Sequence

from molecule_editor.config import elements as element_config
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.startup_trace import startup_span

_BOND_DISTANCE_SCALE = 1.25
_BOND_DISTANCE_MARGIN = 0.10
_MIN_BOND_DISTANCE = 0.35
_MAX_ALL_PAIR_WATCH_ATOMS = 256
_MAX_NEAR_PAIR_WATCH_ATOMS = 1024
_BOND_BREAK_THRESHOLD_SCALE = 1.80
_BOND_BREAK_REFERENCE_RATIO = 2.05
_BOND_RATIO_UPPER_LIMIT = 1.80
_BOND_RATIO_LOWER_LIMIT = 0.55
_BOND_FORMATION_THRESHOLD_SCALE = 0.90
_TOPOLOGY_METADATA_KEYS = (
    "explicit_bond_orders",
    "bond_order_source",
    "bond_connectivity_source",
    "bond_order_inference",
    "bond_order_inference_details",
    "aromatic_display_mode",
    "atom_properties",
    "bond_properties",
    "chem_annotations",
)

AtomRecord = tuple[str, float, float, float, float]
BondRecord = tuple[int, int, int]
WatchPair = tuple[int, int, float]


@dataclass(frozen=True)
class TopologyCompatibilityAssessment:
    """Explain whether a frame can reuse an existing trajectory topology.

    ``requires_confirmation`` marks geometry excursions that should be observed
    in two consecutive XYZ frames before a new topology segment is committed.
    Atom-count/order changes and physically impossible short contacts remain
    immediate fallbacks.
    """

    compatible: bool
    reasons: tuple[str, ...] = ()
    signatures: tuple[tuple[str, int, int], ...] = ()
    requires_confirmation: bool = False
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def primary_reason(self) -> str:
        return self.reasons[0] if self.reasons else ""

    def confirms(self, previous: "TopologyCompatibilityAssessment") -> bool:
        if self.compatible or previous.compatible:
            return False
        current = {(i, j) for _reason, i, j in self.signatures}
        prior = {(i, j) for _reason, i, j in previous.signatures}
        if current or prior:
            return bool(current.intersection(prior))
        return bool(set(self.reasons).intersection(previous.reasons))


def atom_records(atoms: Iterable[Atom]) -> tuple[AtomRecord, ...]:
    return tuple(
        (
            str(atom.symbol),
            float(atom.x),
            float(atom.y),
            float(atom.z),
            float(getattr(atom, "charge", 0.0)),
        )
        for atom in atoms
    )


def _distance2(a: AtomRecord, b: AtomRecord) -> float:
    dx = b[1] - a[1]
    dy = b[2] - a[2]
    dz = b[3] - a[3]
    return dx * dx + dy * dy + dz * dz


def _bond_threshold(symbol_a: str, symbol_b: str) -> float:
    ra = float(element_config.ELEMENT_CONFIG.covalent_radius(symbol_a))
    rb = float(element_config.ELEMENT_CONFIG.covalent_radius(symbol_b))
    return _BOND_DISTANCE_SCALE * (ra + rb) + _BOND_DISTANCE_MARGIN


def _shared_metadata_from_molecule(mol: Molecule) -> dict[str, Any]:
    metadata = getattr(mol, "metadata", {}) or {}
    return {key: metadata[key] for key in _TOPOLOGY_METADATA_KEYS if key in metadata}


@dataclass(frozen=True)
class SharedFrameTopology:
    """Immutable bond graph plus conservative geometry-change sentinels."""

    symbols: tuple[str, ...]
    bonds: tuple[BondRecord, ...]
    reference_lengths: tuple[float, ...]
    watched_nonbond_pairs: tuple[WatchPair, ...]
    metadata: dict[str, Any]
    segment: int = 1

    @classmethod
    def from_molecule(cls, mol: Molecule, *, segment: int = 1) -> "SharedFrameTopology":
        records = atom_records(mol.atoms)
        bond_records = tuple((int(b.i), int(b.j), int(b.order)) for b in mol.bonds)
        reference_lengths = tuple(sqrt(_distance2(records[i], records[j])) for i, j, _order in bond_records)
        bonded = {(min(i, j), max(i, j)) for i, j, _order in bond_records}
        watched: list[WatchPair] = []
        if len(records) <= _MAX_NEAR_PAIR_WATCH_ATOMS:
            watch_all = len(records) <= _MAX_ALL_PAIR_WATCH_ATOMS
            for i in range(len(records) - 1):
                for j in range(i + 1, len(records)):
                    if (i, j) in bonded:
                        continue
                    threshold = _bond_threshold(records[i][0], records[j][0])
                    # Small and medium molecular trajectories can afford a full
                    # non-bonded sentinel set.  This catches ring closure or bond
                    # formation even when the pair was initially far apart.
                    if watch_all or _distance2(records[i], records[j]) <= (1.80 * threshold) ** 2:
                        watched.append((i, j, threshold))
        return cls(
            symbols=tuple(record[0] for record in records),
            bonds=bond_records,
            reference_lengths=reference_lengths,
            watched_nonbond_pairs=tuple(watched),
            metadata=_shared_metadata_from_molecule(mol),
            segment=max(1, int(segment)),
        )

    def assess_compatibility(self, records: Sequence[AtomRecord]) -> TopologyCompatibilityAssessment:
        if len(records) != len(self.symbols):
            return TopologyCompatibilityAssessment(
                False,
                ("atom_count_changed",),
                requires_confirmation=False,
                details={"expected_atom_count": len(self.symbols), "actual_atom_count": len(records)},
            )
        symbols = tuple(record[0] for record in records)
        if symbols != self.symbols:
            mismatch = next((index for index, pair in enumerate(zip(self.symbols, symbols)) if pair[0] != pair[1]), -1)
            return TopologyCompatibilityAssessment(
                False,
                ("element_order_changed",),
                requires_confirmation=False,
                details={"first_mismatch_index": mismatch},
            )

        reasons: list[str] = []
        signatures: list[tuple[str, int, int]] = []
        ratios: list[float] = []
        min_distance = float("inf")
        for (i, j, _order), reference_length in zip(self.bonds, self.reference_lengths):
            distance = sqrt(_distance2(records[i], records[j]))
            min_distance = min(min_distance, distance)
            if distance <= _MIN_BOND_DISTANCE:
                reasons.append("short_contact_detected")
                signatures.append(("short_contact_detected", min(i, j), max(i, j)))
                continue
            ratio = distance / max(reference_length, 1.0e-12)
            ratios.append(ratio)
            threshold = _bond_threshold(records[i][0], records[j][0])
            break_limit = max(
                _BOND_BREAK_THRESHOLD_SCALE * threshold,
                _BOND_BREAK_REFERENCE_RATIO * reference_length,
            )
            if distance >= break_limit:
                reasons.append("bond_break_detected")
                signatures.append(("bond_break_detected", min(i, j), max(i, j)))
            elif ratio >= _BOND_RATIO_UPPER_LIMIT or ratio <= _BOND_RATIO_LOWER_LIMIT:
                reasons.append("distance_ratio_exceeded")
                signatures.append(("distance_ratio_exceeded", min(i, j), max(i, j)))

        for i, j, threshold in self.watched_nonbond_pairs:
            distance = sqrt(_distance2(records[i], records[j]))
            min_distance = min(min_distance, distance)
            if distance <= _MIN_BOND_DISTANCE:
                reasons.append("short_contact_detected")
                signatures.append(("short_contact_detected", i, j))
            elif distance < (_BOND_FORMATION_THRESHOLD_SCALE * threshold):
                reasons.append("bond_formation_detected")
                signatures.append(("bond_formation_detected", i, j))

        if not reasons:
            return TopologyCompatibilityAssessment(
                True,
                details={
                    "maximum_bond_length_ratio": max(ratios, default=1.0),
                    "minimum_bond_length_ratio": min(ratios, default=1.0),
                    "minimum_watched_distance": min_distance if min_distance != float("inf") else None,
                },
            )

        priority = {
            "short_contact_detected": 0,
            "bond_break_detected": 1,
            "bond_formation_detected": 2,
            "distance_ratio_exceeded": 3,
        }
        ordered_reasons = tuple(sorted(set(reasons), key=lambda item: priority.get(item, 99)))
        ordered_signatures = tuple(sorted(set(signatures)))
        immediate = "short_contact_detected" in ordered_reasons
        return TopologyCompatibilityAssessment(
            False,
            ordered_reasons,
            ordered_signatures,
            requires_confirmation=not immediate,
            details={
                "maximum_bond_length_ratio": max(ratios, default=1.0),
                "minimum_bond_length_ratio": min(ratios, default=1.0),
                "minimum_watched_distance": min_distance if min_distance != float("inf") else None,
            },
        )

    def is_compatible(self, records: Sequence[AtomRecord]) -> bool:
        return self.assess_compatibility(records).compatible


class LazyFrameMolecule(Molecule):
    """Molecule-compatible frame backed by compact coordinate/topology records."""

    def __init__(
        self,
        *,
        name: str,
        path: str,
        records: Sequence[AtomRecord],
        topology: SharedFrameTopology,
        source_format: str,
        comment: str = "",
        read_only: bool = True,
        metadata: dict[str, Any] | None = None,
        cube: Any = None,
        modified: bool = False,
    ) -> None:
        self.name = str(name)
        self.path = str(path)
        self.source_format = str(source_format)
        self.comment = str(comment)
        self.read_only = bool(read_only)
        self.metadata = dict(metadata or {})
        self.cube = cube
        self.modified = bool(modified)
        self._frame_records = tuple(records)
        self._shared_topology = topology
        self._atoms_materialized: list[Atom] | None = None
        self._bonds_materialized: list[Bond] | None = None
        self.metadata.update(topology.metadata)
        self.metadata.update(
            {
                "shared_frame_topology": True,
                "shared_topology_segment": int(topology.segment),
                "lazy_frame_storage": "coordinate_buffer",
                "lazy_frame_atom_count": len(self._frame_records),
                "lazy_frame_bond_count": len(topology.bonds),
                "bond_order_inference_shared": True,
            }
        )

    @property
    def is_materialized(self) -> bool:
        return self._atoms_materialized is not None and self._bonds_materialized is not None

    @property
    def atoms(self) -> list[Atom]:
        if self._atoms_materialized is None:
            with startup_span(
                "frame.lazy_materialize_atoms",
                atom_count=len(self._frame_records),
                source_format=self.source_format,
            ):
                self._atoms_materialized = [Atom(symbol, x, y, z, charge) for symbol, x, y, z, charge in self._frame_records]
        return self._atoms_materialized

    @atoms.setter
    def atoms(self, value: Sequence[Atom]) -> None:
        self._atoms_materialized = list(value)
        self._frame_records = atom_records(self._atoms_materialized)

    @property
    def bonds(self) -> list[Bond]:
        if self._bonds_materialized is None:
            with startup_span(
                "frame.lazy_materialize_bonds",
                bond_count=len(self._shared_topology.bonds),
                source_format=self.source_format,
            ):
                self._bonds_materialized = [Bond(i, j, order) for i, j, order in self._shared_topology.bonds]
        return self._bonds_materialized

    @bonds.setter
    def bonds(self, value: Sequence[Bond]) -> None:
        self._bonds_materialized = list(value)

    def iter_positions(self):  # noqa: ANN201
        if self._atoms_materialized is not None:
            for atom in self._atoms_materialized:
                yield float(atom.x), float(atom.y), float(atom.z)
            return
        for _symbol, x, y, z, _charge in self._frame_records:
            yield float(x), float(y), float(z)

    def materialize(self) -> "LazyFrameMolecule":
        _ = self.atoms
        _ = self.bonds
        return self

    def __repr__(self) -> str:
        return (
            f"LazyFrameMolecule(name={self.name!r}, source_format={self.source_format!r}, "
            f"atom_count={len(self._frame_records)}, bond_count={len(self._shared_topology.bonds)}, "
            f"materialized={self.is_materialized})"
        )

    def __deepcopy__(self, memo: dict[int, Any]) -> "LazyFrameMolecule":
        cached = memo.get(id(self))
        if cached is not None:
            return cached
        copied = LazyFrameMolecule(
            name=self.name,
            path=self.path,
            records=self._frame_records,
            topology=self._shared_topology,
            source_format=self.source_format,
            comment=self.comment,
            read_only=self.read_only,
            metadata=deepcopy(self.metadata, memo),
            cube=deepcopy(self.cube, memo),
            modified=self.modified,
        )
        memo[id(self)] = copied
        if self._atoms_materialized is not None:
            copied._atoms_materialized = deepcopy(self._atoms_materialized, memo)
        if self._bonds_materialized is not None:
            copied._bonds_materialized = deepcopy(self._bonds_materialized, memo)
        return copied


def lazy_frame_from_atoms(
    mol: Molecule,
    topology: SharedFrameTopology,
    *,
    line_start: int | None = None,
    line_end: int | None = None,
) -> LazyFrameMolecule:
    metadata = dict(mol.metadata)
    if line_start is not None:
        metadata["lazy_frame_line_start"] = int(line_start)
    if line_end is not None:
        metadata["lazy_frame_line_end"] = int(line_end)
    if mol.path:
        metadata["lazy_frame_source_path"] = str(mol.path)
    return LazyFrameMolecule(
        name=mol.name,
        path=mol.path,
        records=atom_records(mol.atoms),
        topology=topology,
        source_format=mol.source_format,
        comment=mol.comment,
        read_only=mol.read_only,
        metadata=metadata,
        cube=mol.cube,
        modified=mol.modified,
    )



def propagate_shared_topology_bond_orders(
    molecules: Iterable[Molecule],
    anchor: Molecule,
    orders: Sequence[int],
    *,
    summary: dict[str, Any] | None = None,
) -> int:
    """Propagate enriched anchor bond orders to compatible lazy frames.

    Stable trajectory frames retain the immutable topology object captured from
    their anchor frame.  When deferred bond-order inference enriches that anchor,
    replace the shared topology for frames from the same source and topology
    segment.  Already-materialized frame bonds are updated in place as well.
    """

    anchor_metadata = getattr(anchor, "metadata", {}) or {}
    segment = anchor_metadata.get("shared_topology_segment")
    if segment is None:
        return 0
    source_path = str(getattr(anchor, "path", "") or "")
    normalized_orders = tuple(int(order) for order in orders)
    replacements: dict[int, SharedFrameTopology] = {}
    updated = 0
    for candidate in molecules:
        if candidate is anchor or str(getattr(candidate, "path", "") or "") != source_path:
            continue
        metadata = getattr(candidate, "metadata", {}) or {}
        if metadata.get("shared_topology_segment") != segment:
            continue
        anchor_job_index = anchor_metadata.get("job_index")
        if anchor_job_index is not None and metadata.get("job_index") != anchor_job_index:
            continue
        topology = getattr(candidate, "_shared_topology", None)
        if not isinstance(topology, SharedFrameTopology) or len(topology.bonds) != len(normalized_orders):
            continue
        replacement = replacements.get(id(topology))
        if replacement is None:
            shared_metadata = dict(topology.metadata)
            if summary is not None:
                shared_metadata["bond_order_inference"] = dict(summary)
            replacement = replace(
                topology,
                bonds=tuple((i, j, normalized_orders[index]) for index, (i, j, _order) in enumerate(topology.bonds)),
                metadata=shared_metadata,
            )
            replacements[id(topology)] = replacement
        candidate._shared_topology = replacement
        materialized = getattr(candidate, "_bonds_materialized", None)
        if materialized is not None:
            for bond, order in zip(materialized, normalized_orders):
                bond.order = int(order)
        if isinstance(metadata, dict):
            metadata["bond_order_inference_shared"] = True
            if summary is not None:
                metadata["bond_order_inference"] = dict(summary)
            metadata.pop("bond_order_inference_pending", None)
        updated += 1
    return updated

def iter_molecule_positions(mol: Molecule | None):  # noqa: ANN201
    if mol is None:
        return
    if isinstance(mol, LazyFrameMolecule):
        yield from mol.iter_positions()
        return
    for atom in getattr(mol, "atoms", []) or []:
        yield float(atom.x), float(atom.y), float(atom.z)


def molecule_atom_count(mol: Molecule | None) -> int:
    if mol is None:
        return 0
    metadata = getattr(mol, "metadata", {}) or {}
    if isinstance(metadata, dict) and "lazy_frame_atom_count" in metadata:
        return int(metadata.get("lazy_frame_atom_count") or 0)
    return len(getattr(mol, "atoms", []) or [])


def molecule_bond_count(mol: Molecule | None) -> int:
    if mol is None:
        return 0
    metadata = getattr(mol, "metadata", {}) or {}
    if isinstance(metadata, dict) and "lazy_frame_bond_count" in metadata:
        return int(metadata.get("lazy_frame_bond_count") or 0)
    return len(getattr(mol, "bonds", []) or [])


__all__ = [
    "AtomRecord",
    "LazyFrameMolecule",
    "SharedFrameTopology",
    "TopologyCompatibilityAssessment",
    "atom_records",
    "lazy_frame_from_atoms",
    "iter_molecule_positions",
    "molecule_atom_count",
    "molecule_bond_count",
    "propagate_shared_topology_bond_orders",
]
