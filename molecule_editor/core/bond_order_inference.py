from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from math import dist
from typing import Any, Iterable, Sequence

from molecule_editor.core.chem_annotations import mark_bond_aromatic
from molecule_editor.core.models import AROMATIC_BOND_ORDER, Molecule, normalize_bond_order

BOND_ORDER_INFERENCE_SUMMARY_KEY = "bond_order_inference"
BOND_ORDER_INFERENCE_DETAILS_KEY = "bond_order_inference_details"
BOND_ORDER_INFERENCE_PENDING_KEY = "bond_order_inference_pending"
BOND_ORDER_INFERENCE_DEFERRED_ATOM_THRESHOLD = 10_000
BOND_ORDER_INFERENCE_DEFERRED_BOND_THRESHOLD = 10_000
DEFAULT_BOND_ORDER_INFERENCE_METHOD = "distance_valence_v1"
DEFAULT_BOND_ORDER_INFERENCE_MODE = "conservative"


@dataclass(frozen=True)
class BondLengthReference:
    """Reference length used for conservative distance-based bond-order perception."""

    symbols: tuple[str, str]
    order: int
    length: float
    tolerance: float
    label: str

    @property
    def key(self) -> tuple[str, str]:
        left = str(self.symbols[0])
        right = str(self.symbols[1])
        return tuple(sorted((left, right)))  # type: ignore[return-value]


@dataclass(frozen=True)
class BondOrderCandidate:
    """Per-bond decision record for automatic bond order inference."""

    bond_index: int
    i: int
    j: int
    symbols: tuple[str, str]
    distance: float
    current_order: int
    proposed_order: int
    confidence: float
    reason: str
    ambiguous: bool = False
    skipped: bool = False
    valence_adjusted: bool = False

    def to_metadata(self) -> dict[str, Any]:
        data = asdict(self)
        data["symbols"] = [str(self.symbols[0]), str(self.symbols[1])]
        data["atoms"] = [int(self.i), int(self.j)]
        data["distance"] = float(self.distance)
        data["current_order"] = int(self.current_order)
        data["assigned_order"] = int(self.proposed_order)
        return data


@dataclass(frozen=True)
class BondOrderInferenceReport:
    """Summary returned by :func:`infer_bond_orders`."""

    method: str
    mode: str
    applied: bool
    changed_count: int
    ambiguous_count: int
    skipped_count: int
    candidates: tuple[BondOrderCandidate, ...]
    warnings: tuple[str, ...] = ()

    @property
    def total_count(self) -> int:
        return len(self.candidates)

    def summary_metadata(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "mode": self.mode,
            "applied": bool(self.applied),
            "changed_count": int(self.changed_count),
            "ambiguous_count": int(self.ambiguous_count),
            "skipped_count": int(self.skipped_count),
            "candidate_count": int(len(self.candidates)),
            "valence_adjusted_count": int(sum(1 for c in self.candidates if bool(c.valence_adjusted))),
            "warnings": [str(w) for w in self.warnings],
        }

    def details_metadata(self) -> list[dict[str, Any]]:
        return [candidate.to_metadata() for candidate in self.candidates]


_SUPPORTED_MODES = {DEFAULT_BOND_ORDER_INFERENCE_MODE}


# Kept as a compatibility/export constant for callers that imported the
# 1.1.189 source-format allowlist.  Since 1.1.192 load-time bond-order
# inference is no longer gated by file extension/source_format; it is gated by
# whether explicit bond-order information was actually read from the input.
AUTO_BOND_ORDER_INFERENCE_SOURCE_FORMATS = frozenset()


def normalize_inference_mode(value: object) -> str:
    text = str(value or DEFAULT_BOND_ORDER_INFERENCE_MODE).strip().lower()
    aliases = {
        "none": "off",
        "disabled": "off",
        "disable": "off",
        "false": "off",
        "0": "off",
        "on": DEFAULT_BOND_ORDER_INFERENCE_MODE,
        "true": DEFAULT_BOND_ORDER_INFERENCE_MODE,
        "1": DEFAULT_BOND_ORDER_INFERENCE_MODE,
    }
    text = aliases.get(text, text)
    if text == "off":
        return "off"
    if text in _SUPPORTED_MODES:
        return text
    return DEFAULT_BOND_ORDER_INFERENCE_MODE


def molecule_all_bonds_are_single(mol: Molecule) -> bool:
    return all(int(normalize_bond_order(getattr(bond, "order", 1))) == 1 for bond in getattr(mol, "bonds", []) or [])


def has_explicit_bond_order_information(mol: Molecule) -> bool:
    """Return whether the loaded structure supplied bond orders explicitly.

    This deliberately does not mean "has bonds".  PDB CONECT records, RDKit
    proximity bonds, and Molevia distance-inferred bonds provide connectivity
    but do not encode whether a bond is single/double/triple/aromatic.  Those
    structures should still be eligible for conservative bond-order inference.
    MOL/SDF/MOL2 and other readers that truly read bond order values set
    ``metadata["explicit_bond_orders"] = True``.
    """

    metadata = getattr(mol, "metadata", None)
    return isinstance(metadata, dict) and bool(metadata.get("explicit_bond_orders"))


def mark_explicit_bond_orders(mol: Molecule, *, source: str = "file") -> Molecule:
    """Mark a molecule as having explicit bond orders from an input source."""

    metadata = getattr(mol, "metadata", None)
    if not isinstance(metadata, dict):
        mol.metadata = {}
        metadata = mol.metadata
    metadata["explicit_bond_orders"] = True
    metadata.setdefault("bond_order_source", str(source or "file"))
    return mol


def mark_inferred_bond_connectivity(mol: Molecule, *, source: str = "distance") -> Molecule:
    """Mark connectivity as inferred rather than read with explicit orders."""

    metadata = getattr(mol, "metadata", None)
    if not isinstance(metadata, dict):
        mol.metadata = {}
        metadata = mol.metadata
    metadata.setdefault("bond_connectivity_source", str(source or "distance"))
    metadata.setdefault("explicit_bond_orders", False)
    return mol


def should_auto_infer_bond_orders(mol: Molecule, *, mode: object = DEFAULT_BOND_ORDER_INFERENCE_MODE) -> bool:
    """Return whether automatic load-time bond-order inference should run.

    Since 1.1.192 this is decided from the loaded molecule metadata rather than
    from the file extension/source_format.  If the input did not provide
    explicit bond-order values and all currently available bonds are single, the
    conservative distance+valence inference may run.
    """

    if normalize_inference_mode(mode) == "off":
        return False
    if mol is None or not getattr(mol, "bonds", None):
        return False
    if not molecule_all_bonds_are_single(mol):
        return False
    if has_explicit_bond_order_information(mol):
        return False
    return True


def has_applied_bond_order_inference_report(
    mol: Molecule,
    *,
    mode: object = DEFAULT_BOND_ORDER_INFERENCE_MODE,
    method: str = DEFAULT_BOND_ORDER_INFERENCE_METHOD,
) -> bool:
    """Return whether ``mol`` already stores a matching applied report.

    Several file readers finalize molecules by running conservative bond-order
    inference themselves, while the reader dispatcher performs the same
    load-time safety pass after normalizing returned molecules.  For molecules
    whose bond orders remain single, the old dispatcher pass repeated the full
    distance/valence scan because the normal gate still considered them
    eligible.  The stored report is a stable marker that the same load-time
    inference mode has already been applied for the just-read molecule.
    """

    if mol is None or normalize_inference_mode(mode) == "off":
        return False
    metadata = getattr(mol, "metadata", None)
    if not isinstance(metadata, dict):
        return False
    summary = metadata.get(BOND_ORDER_INFERENCE_SUMMARY_KEY)
    if not isinstance(summary, dict):
        return False
    return (
        bool(summary.get("applied"))
        and str(summary.get("method", "")) == str(method)
        and str(summary.get("mode", "")).strip().lower() == normalize_inference_mode(mode)
    )




def should_defer_bond_order_inference(
    mol: Molecule,
    *,
    mode: object = DEFAULT_BOND_ORDER_INFERENCE_MODE,
) -> bool:
    """Return whether load-time bond-order enrichment should run after first visual.

    Only very large structures whose connectivity was inferred from geometry are
    deferred. Explicit bond-order formats, crystals, small molecules, and an
    explicitly disabled inference mode keep their existing synchronous path.
    """

    normalized = normalize_inference_mode(mode)
    if normalized == "off" or mol is None:
        return False
    metadata = getattr(mol, "metadata", None)
    if not isinstance(metadata, dict):
        return False
    if bool(metadata.get("crystal_view")) or str(metadata.get("document_kind", "")).lower() == "crystal":
        return False
    if has_explicit_bond_order_information(mol):
        return False
    if str(metadata.get("bond_connectivity_source", "")).strip().lower() not in {"distance", "coordinate_text", "inferred"}:
        return False
    return (
        len(getattr(mol, "atoms", ()) or ()) >= BOND_ORDER_INFERENCE_DEFERRED_ATOM_THRESHOLD
        or len(getattr(mol, "bonds", ()) or ()) >= BOND_ORDER_INFERENCE_DEFERRED_BOND_THRESHOLD
    )


def mark_bond_order_inference_pending(
    mol: Molecule,
    *,
    mode: object = DEFAULT_BOND_ORDER_INFERENCE_MODE,
) -> Molecule:
    if not isinstance(getattr(mol, "metadata", None), dict):
        mol.metadata = {}
    mol.metadata[BOND_ORDER_INFERENCE_PENDING_KEY] = True
    mol.metadata["bond_order_inference_pending_mode"] = normalize_inference_mode(mode)
    mol.metadata["bond_order_inference_preview_connectivity"] = "single"
    return mol


def apply_auto_bond_order_inference_if_needed(
    mol: Molecule,
    *,
    mode: object = DEFAULT_BOND_ORDER_INFERENCE_MODE,
    preserve_explicit: bool = True,
) -> BondOrderInferenceReport | None:
    """Apply load-time bond-order inference unless it already ran.

    This helper is intended for dispatcher-level post-processing.  It keeps
    reader-level finalization as the single source of work when the reader has
    already stored a matching applied report, but still falls back to the normal
    inference gate for readers that only provide connectivity.
    """

    metadata = getattr(mol, "metadata", None)
    if isinstance(metadata, dict) and metadata.get("skip_auto_bond_order_inference"):
        metadata.setdefault("bond_order_inference_skipped", str(metadata["skip_auto_bond_order_inference"]))
        return None
    if isinstance(metadata, dict) and (
        bool(metadata.get("crystal_view"))
        or str(metadata.get("tree_kind", "")).strip().lower() == "crystal"
        or str(metadata.get("document_kind", "")).strip().lower() == "crystal"
    ):
        metadata.setdefault("bond_order_inference_skipped", "crystal_display_connectivity")
        return None
    if isinstance(metadata, dict) and bool(metadata.get("bond_order_inference_shared")):
        return None
    if should_defer_bond_order_inference(mol, mode=mode):
        mark_bond_order_inference_pending(mol, mode=mode)
        return None
    if isinstance(metadata, dict) and bool(metadata.get(BOND_ORDER_INFERENCE_PENDING_KEY)):
        return None
    if has_applied_bond_order_inference_report(mol, mode=mode):
        return None
    return apply_auto_bond_order_inference(mol, mode=mode, preserve_explicit=preserve_explicit)


def apply_auto_bond_order_inference(
    mol: Molecule,
    *,
    mode: object = DEFAULT_BOND_ORDER_INFERENCE_MODE,
    preserve_explicit: bool = True,
) -> BondOrderInferenceReport | None:
    """Apply load-time bond-order inference when source/metadata allow it."""

    normalized = normalize_inference_mode(mode)
    if normalized == "off" or not should_auto_infer_bond_orders(mol, mode=normalized):
        return None
    return infer_bond_orders(mol, mode=normalized, apply=True, preserve_explicit=preserve_explicit)

# Elements for which distance-only high-order assignment is unsafe.  The list is
# intentionally broad for the conservative Level 1 implementation; metal bonds
# stay as single bonds until a dedicated coordination model is introduced.
_METAL_SYMBOLS = {
    "Li",
    "Be",
    "Na",
    "Mg",
    "Al",
    "K",
    "Ca",
    "Sc",
    "Ti",
    "V",
    "Cr",
    "Mn",
    "Fe",
    "Co",
    "Ni",
    "Cu",
    "Zn",
    "Ga",
    "Rb",
    "Sr",
    "Y",
    "Zr",
    "Nb",
    "Mo",
    "Tc",
    "Ru",
    "Rh",
    "Pd",
    "Ag",
    "Cd",
    "In",
    "Sn",
    "Cs",
    "Ba",
    "La",
    "Ce",
    "Pr",
    "Nd",
    "Pm",
    "Sm",
    "Eu",
    "Gd",
    "Tb",
    "Dy",
    "Ho",
    "Er",
    "Tm",
    "Yb",
    "Lu",
    "Hf",
    "Ta",
    "W",
    "Re",
    "Os",
    "Ir",
    "Pt",
    "Au",
    "Hg",
    "Tl",
    "Pb",
    "Bi",
    "Po",
    "Fr",
    "Ra",
    "Ac",
    "Th",
    "Pa",
    "U",
    "Np",
    "Pu",
}

# Tolerances are deliberately narrow for high-order C-C/C-N assignments so that
# aromatic-like or resonance-averaged distances do not become double bonds in the
# Level 1 implementation.
_BOND_LENGTH_REFERENCES: tuple[BondLengthReference, ...] = (
    BondLengthReference(("C", "C"), 1, 1.54, 0.12, "C-C"),
    BondLengthReference(("C", "C"), 2, 1.34, 0.04, "C=C"),
    BondLengthReference(("C", "C"), 3, 1.20, 0.04, "C#C"),
    BondLengthReference(("C", "N"), 1, 1.47, 0.10, "C-N"),
    BondLengthReference(("C", "N"), 2, 1.28, 0.05, "C=N"),
    BondLengthReference(("C", "N"), 3, 1.16, 0.04, "C#N"),
    BondLengthReference(("C", "O"), 1, 1.43, 0.10, "C-O"),
    BondLengthReference(("C", "O"), 2, 1.23, 0.06, "C=O"),
    BondLengthReference(("C", "S"), 1, 1.82, 0.12, "C-S"),
    BondLengthReference(("C", "S"), 2, 1.60, 0.07, "C=S"),
    BondLengthReference(("N", "N"), 1, 1.45, 0.11, "N-N"),
    BondLengthReference(("N", "N"), 2, 1.25, 0.06, "N=N"),
    BondLengthReference(("N", "N"), 3, 1.10, 0.05, "N#N"),
    BondLengthReference(("N", "O"), 1, 1.40, 0.11, "N-O"),
    BondLengthReference(("N", "O"), 2, 1.21, 0.06, "N=O"),
    BondLengthReference(("O", "O"), 1, 1.48, 0.12, "O-O"),
    BondLengthReference(("O", "O"), 2, 1.21, 0.06, "O=O"),
    BondLengthReference(("P", "O"), 1, 1.61, 0.12, "P-O"),
    BondLengthReference(("P", "O"), 2, 1.48, 0.06, "P=O"),
    BondLengthReference(("S", "O"), 1, 1.58, 0.12, "S-O"),
    BondLengthReference(("S", "O"), 2, 1.43, 0.06, "S=O"),
    BondLengthReference(("S", "N"), 1, 1.73, 0.12, "S-N"),
    BondLengthReference(("S", "N"), 2, 1.55, 0.07, "S=N"),
    BondLengthReference(("P", "N"), 1, 1.70, 0.12, "P-N"),
    BondLengthReference(("P", "N"), 2, 1.55, 0.07, "P=N"),
)

_REFERENCES_BY_PAIR: dict[tuple[str, str], tuple[BondLengthReference, ...]] = {}
for _ref in _BOND_LENGTH_REFERENCES:
    _REFERENCES_BY_PAIR.setdefault(_ref.key, ())
    _REFERENCES_BY_PAIR[_ref.key] = _REFERENCES_BY_PAIR[_ref.key] + (_ref,)

_MIN_HIGH_ORDER_CLEARANCE_ANGSTROM = 0.07
_MIN_SINGLE_CLEARANCE_ANGSTROM = 0.08
_MIN_HIGH_ORDER_CONFIDENCE = 0.50
_VALENCE_EPSILON = 1.0e-6

# Distance-only aromatic/non-localized bond perception for 1.1.194.  Earlier
# versions required a planar six-member C/N ring.  The current rule intentionally
# uses only pair-specific bond-length references and the Level 2 valence check:
# if a bond length is in the resonance-averaged region between the single and
# double reference for that element pair, it may be displayed as aromatic
# (Molevia order=4).  Pairs without single+double references remain skipped.
_AROMATIC_ENDPOINT_CLEARANCE_ANGSTROM = 0.025
_AROMATIC_CONFIDENCE = 0.78

# Conservative neutral-valence ceilings for Level 2 correction.  These are
# intentionally stricter than some builder hydrogen-planning rules because bond
# order perception should avoid inventing over-valent neutral atoms from pure 3D
# coordinates.  Unknown elements and metals are not constrained here.
_VALENCE_LIMITS: dict[str, float] = {
    "H": 1.0,
    "B": 4.0,
    "C": 4.0,
    "N": 4.0,
    "O": 2.0,
    "F": 1.0,
    "Si": 4.0,
    "P": 5.0,
    "S": 6.0,
    "Cl": 1.0,
    "Br": 1.0,
    "I": 1.0,
}


def _normalized_symbol(symbol: str) -> str:
    text = str(symbol or "").strip()
    if not text:
        return ""
    if len(text) == 1:
        return text.upper()
    return text[0].upper() + text[1:].lower()


def _pair_key(a: str, b: str) -> tuple[str, str]:
    left = _normalized_symbol(a)
    right = _normalized_symbol(b)
    return tuple(sorted((left, right)))  # type: ignore[return-value]


def _is_metal(symbol: str) -> bool:
    return _normalized_symbol(symbol) in _METAL_SYMBOLS


def _normalized_mode(mode: str | None) -> str:
    normalized = str(mode or DEFAULT_BOND_ORDER_INFERENCE_MODE).strip().lower()
    if normalized not in _SUPPORTED_MODES:
        return DEFAULT_BOND_ORDER_INFERENCE_MODE
    return normalized


def _empty_report(*, mode: str, applied: bool, warning: str | None = None) -> BondOrderInferenceReport:
    warnings = (warning,) if warning else ()
    return BondOrderInferenceReport(
        method=DEFAULT_BOND_ORDER_INFERENCE_METHOD,
        mode=mode,
        applied=bool(applied),
        changed_count=0,
        ambiguous_count=0,
        skipped_count=0,
        candidates=(),
        warnings=warnings,
    )


def _confidence(distance: float, reference: BondLengthReference) -> float:
    if reference.tolerance <= 0:
        return 0.0
    return max(0.0, min(1.0, 1.0 - abs(float(distance) - reference.length) / reference.tolerance))


def _reference_differences(
    distance: float, references: Sequence[BondLengthReference]
) -> list[tuple[float, BondLengthReference]]:
    differences = [(abs(float(distance) - ref.length), ref) for ref in references]
    return sorted(differences, key=lambda item: (item[0], item[1].order, item[1].label))


def _single_reference(references: Sequence[BondLengthReference]) -> BondLengthReference | None:
    for ref in references:
        if int(ref.order) == 1:
            return ref
    return None


def _propose_distance_order(
    *,
    symbols: tuple[str, str],
    distance: float,
    current_order: int,
    preserve_explicit: bool,
) -> BondOrderCandidate:
    pair = _pair_key(symbols[0], symbols[1])
    normalized_symbols = (_normalized_symbol(symbols[0]), _normalized_symbol(symbols[1]))

    # Explicit higher-order bonds from MOL/SDF/MOL2 or manual edits are not
    # overwritten by the automatic perception path unless the caller explicitly
    # opts out of preservation.
    if preserve_explicit and current_order != 1:
        return BondOrderCandidate(
            bond_index=-1,
            i=-1,
            j=-1,
            symbols=normalized_symbols,
            distance=float(distance),
            current_order=current_order,
            proposed_order=current_order,
            confidence=1.0,
            reason="preserve_current_order:explicit",
        )

    if "H" in pair:
        return BondOrderCandidate(
            bond_index=-1,
            i=-1,
            j=-1,
            symbols=normalized_symbols,
            distance=float(distance),
            current_order=current_order,
            proposed_order=1,
            confidence=1.0,
            reason="single_only:hydrogen",
        )

    if any(_is_metal(symbol) for symbol in pair):
        return BondOrderCandidate(
            bond_index=-1,
            i=-1,
            j=-1,
            symbols=normalized_symbols,
            distance=float(distance),
            current_order=current_order,
            proposed_order=1,
            confidence=1.0,
            reason="skipped:metal_bond",
            skipped=True,
        )

    references = _REFERENCES_BY_PAIR.get(pair)
    if not references:
        return BondOrderCandidate(
            bond_index=-1,
            i=-1,
            j=-1,
            symbols=normalized_symbols,
            distance=float(distance),
            current_order=current_order,
            proposed_order=1,
            confidence=0.0,
            reason="skipped:no_reference_length",
            skipped=True,
        )

    differences = _reference_differences(distance, references)
    best_diff, best_ref = differences[0]
    second_best_diff = differences[1][0] if len(differences) > 1 else float("inf")
    single_ref = _single_reference(references)
    single_diff = abs(float(distance) - single_ref.length) if single_ref is not None else float("inf")
    conf = _confidence(distance, best_ref)

    if int(best_ref.order) == 1:
        return BondOrderCandidate(
            bond_index=-1,
            i=-1,
            j=-1,
            symbols=normalized_symbols,
            distance=float(distance),
            current_order=current_order,
            proposed_order=1,
            confidence=conf,
            reason=f"distance_match:{best_ref.label}:single",
        )

    high_order_is_clear = (
        best_diff <= best_ref.tolerance
        and conf >= _MIN_HIGH_ORDER_CONFIDENCE
        and (second_best_diff - best_diff) >= _MIN_HIGH_ORDER_CLEARANCE_ANGSTROM
        and (single_diff - best_diff) >= _MIN_SINGLE_CLEARANCE_ANGSTROM
    )
    if high_order_is_clear:
        return BondOrderCandidate(
            bond_index=-1,
            i=-1,
            j=-1,
            symbols=normalized_symbols,
            distance=float(distance),
            current_order=current_order,
            proposed_order=int(best_ref.order),
            confidence=conf,
            reason=f"distance_match:{best_ref.label}",
        )

    near_high_order = bool(int(best_ref.order) > 1 and best_diff <= max(best_ref.tolerance, 0.08))
    return BondOrderCandidate(
        bond_index=-1,
        i=-1,
        j=-1,
        symbols=normalized_symbols,
        distance=float(distance),
        current_order=current_order,
        proposed_order=1,
        confidence=conf,
        reason=f"ambiguous_distance:{best_ref.label}" if near_high_order else "distance_match:single_conservative",
        ambiguous=near_high_order,
    )


def _with_bond_identity(
    candidate: BondOrderCandidate,
    *,
    bond_index: int,
    i: int,
    j: int,
) -> BondOrderCandidate:
    return replace(candidate, bond_index=int(bond_index), i=int(i), j=int(j))


def _effective_order_for_valence(order: int) -> float:
    value = normalize_bond_order(order)
    if int(value) == 4:
        return 1.5
    return float(value)


def _valence_limit_for_symbol(symbol: str) -> float | None:
    normalized = _normalized_symbol(symbol)
    if not normalized or _is_metal(normalized):
        return None
    return _VALENCE_LIMITS.get(normalized)


def _valence_sums(mol: Molecule, candidates: Sequence[BondOrderCandidate]) -> dict[int, float]:
    totals = {index: 0.0 for index in range(len(mol.atoms))}
    for candidate in candidates:
        if candidate.skipped:
            order = candidate.current_order
        else:
            order = candidate.proposed_order
        contribution = _effective_order_for_valence(order)
        if 0 <= candidate.i < len(mol.atoms):
            totals[candidate.i] = totals.get(candidate.i, 0.0) + contribution
        if 0 <= candidate.j < len(mol.atoms):
            totals[candidate.j] = totals.get(candidate.j, 0.0) + contribution
    return totals


def _overfull_atoms(mol: Molecule, candidates: Sequence[BondOrderCandidate]) -> dict[int, tuple[float, float]]:
    totals = _valence_sums(mol, candidates)
    result: dict[int, tuple[float, float]] = {}
    for atom_index, total in totals.items():
        if not (0 <= atom_index < len(mol.atoms)):
            continue
        limit = _valence_limit_for_symbol(mol.atoms[atom_index].symbol)
        if limit is None:
            continue
        if float(total) > float(limit) + _VALENCE_EPSILON:
            result[atom_index] = (float(total), float(limit))
    return result


def _candidate_is_valence_adjustable(candidate: BondOrderCandidate) -> bool:
    if candidate.skipped:
        return False
    if int(candidate.proposed_order) <= 1:
        return False
    if str(candidate.reason).startswith("preserve_current_order:explicit"):
        return False
    return True


def _format_overfull_atom(mol: Molecule, atom_index: int, total: float, limit: float) -> str:
    symbol = mol.atoms[atom_index].symbol if 0 <= atom_index < len(mol.atoms) else "?"
    return f"atom {atom_index + 1} {symbol} valence {total:g}>{limit:g}"


def _references_for_order(
    references: Sequence[BondLengthReference], order: int
) -> BondLengthReference | None:
    for ref in references:
        if int(ref.order) == int(order):
            return ref
    return None


def _propose_aromatic_distance_order(candidate: BondOrderCandidate) -> BondOrderCandidate:
    """Return an aromatic candidate when distance alone supports non-localization.

    The rule deliberately does not inspect rings, ring size, ring atom elements,
    planarity, or bond-length spread.  It only checks whether the measured bond
    length falls between the pair's single and double reference lengths, away
    from both endpoints.  Valence constraints are applied afterwards and may
    demote the aromatic proposal back to a single bond.
    """

    if candidate.skipped:
        return candidate
    if str(candidate.reason).startswith("preserve_current_order:explicit"):
        return candidate
    pair = _pair_key(candidate.symbols[0], candidate.symbols[1])
    if "H" in pair or any(_is_metal(symbol) for symbol in pair):
        return candidate
    references = _REFERENCES_BY_PAIR.get(pair)
    if not references:
        return candidate
    single_ref = _references_for_order(references, 1)
    double_ref = _references_for_order(references, 2)
    if single_ref is None or double_ref is None:
        return candidate

    single_length = float(single_ref.length)
    double_length = float(double_ref.length)
    lower = min(single_length, double_length) + _AROMATIC_ENDPOINT_CLEARANCE_ANGSTROM
    upper = max(single_length, double_length) - _AROMATIC_ENDPOINT_CLEARANCE_ANGSTROM
    distance_value = float(candidate.distance)
    if not (lower <= distance_value <= upper):
        return candidate

    midpoint = 0.5 * (single_length + double_length)
    half_width = max(1.0e-9, 0.5 * abs(single_length - double_length))
    confidence = max(0.0, min(1.0, 1.0 - abs(distance_value - midpoint) / half_width))
    confidence = max(float(candidate.confidence), min(1.0, _AROMATIC_CONFIDENCE + 0.2 * confidence))
    return replace(
        candidate,
        proposed_order=AROMATIC_BOND_ORDER,
        confidence=confidence,
        reason=f"aromatic_distance:{single_ref.label}/{double_ref.label}",
        ambiguous=False,
        skipped=False,
    )


def _apply_aromatic_distance_candidates(candidates: Sequence[BondOrderCandidate]) -> tuple[BondOrderCandidate, ...]:
    return tuple(_propose_aromatic_distance_order(candidate) for candidate in candidates)


def _store_aromatic_metadata_if_applied(mol: Molecule, candidates: Sequence[BondOrderCandidate]) -> None:
    aromatic_bond_indices = [int(candidate.bond_index) for candidate in candidates if int(candidate.proposed_order) == AROMATIC_BOND_ORDER]
    if not aromatic_bond_indices:
        return
    for bond_index in aromatic_bond_indices:
        if 0 <= bond_index < len(mol.bonds):
            mark_bond_aromatic(mol, bond_index, True)
    mol.metadata["aromatic_display_mode"] = "aromatic"


def _apply_valence_constraints(
    mol: Molecule, candidates: Sequence[BondOrderCandidate]
) -> tuple[tuple[BondOrderCandidate, ...], tuple[str, ...]]:
    adjusted = list(candidates)
    warnings: list[str] = []
    demoted: set[int] = set()

    while True:
        overfull = _overfull_atoms(mol, adjusted)
        if not overfull:
            break
        choices: list[tuple[float, int, int, BondOrderCandidate]] = []
        for candidate in adjusted:
            if candidate.bond_index in demoted:
                continue
            if not _candidate_is_valence_adjustable(candidate):
                continue
            if candidate.i not in overfull and candidate.j not in overfull:
                continue
            # Lowest confidence is demoted first.  If confidence ties, demote the
            # larger high-order assignment first because it relieves more valence.
            choices.append((float(candidate.confidence), -int(candidate.proposed_order), int(candidate.bond_index), candidate))
        if not choices:
            for atom_index, (total, limit) in sorted(overfull.items()):
                warnings.append("valence_constraint_unresolved:" + _format_overfull_atom(mol, atom_index, total, limit))
            break
        _, _, _, selected = sorted(choices)[0]
        related = []
        for atom_index in (selected.i, selected.j):
            if atom_index in overfull:
                total, limit = overfull[atom_index]
                related.append(_format_overfull_atom(mol, atom_index, total, limit))
        suffix = "; ".join(related) if related else "overfull atom"
        replacement = replace(
            selected,
            proposed_order=1,
            reason=f"{selected.reason}|valence_demoted:{suffix}",
            ambiguous=True,
            valence_adjusted=True,
        )
        adjusted[selected.bond_index] = replacement
        demoted.add(selected.bond_index)

    valence_adjusted_count = sum(1 for candidate in adjusted if bool(candidate.valence_adjusted))
    if valence_adjusted_count:
        warnings.append(f"valence_constraints_demoted:{valence_adjusted_count}")
    return tuple(adjusted), tuple(warnings)


def _iter_bond_candidates(mol: Molecule, *, preserve_explicit: bool = True) -> Iterable[BondOrderCandidate]:
    atom_count = len(mol.atoms)
    for bond_index, bond in enumerate(mol.bonds):
        i = int(bond.i)
        j = int(bond.j)
        current_order = normalize_bond_order(bond.order)
        if not (0 <= i < atom_count and 0 <= j < atom_count):
            yield BondOrderCandidate(
                bond_index=int(bond_index),
                i=i,
                j=j,
                symbols=("", ""),
                distance=0.0,
                current_order=current_order,
                proposed_order=current_order,
                confidence=0.0,
                reason="skipped:invalid_atom_index",
                skipped=True,
            )
            continue
        atom_i = mol.atoms[i]
        atom_j = mol.atoms[j]
        distance = dist(atom_i.pos(), atom_j.pos())
        proposal = _propose_distance_order(
            symbols=(str(atom_i.symbol), str(atom_j.symbol)),
            distance=float(distance),
            current_order=current_order,
            preserve_explicit=bool(preserve_explicit),
        )
        yield _with_bond_identity(proposal, bond_index=bond_index, i=i, j=j)


def infer_bond_orders(
    mol: Molecule,
    *,
    mode: str = DEFAULT_BOND_ORDER_INFERENCE_MODE,
    apply: bool = True,
    preserve_explicit: bool = True,
) -> BondOrderInferenceReport:
    """Infer and optionally apply bond orders for ``mol``.

    The 1.1.194 implementation keeps the Level 2 distance + valence model and
    uses the same two inputs for aromatic/non-localized display bonds.  A bond
    may become Molevia order=4 when its distance lies in the resonance-averaged
    region between that element pair's single and double references.  No ring
    size, ring atom whitelist, planarity, or topology rule is applied.  Valence
    constraints still demote low-confidence automatic high-order assignments
    when they would overfill neutral main-group valence ceilings.
    """
    normalized_mode = _normalized_mode(mode)
    if mol is None:
        return _empty_report(mode=normalized_mode, applied=False, warning="no molecule")
    if not getattr(mol, "bonds", None):
        report = _empty_report(mode=normalized_mode, applied=bool(apply))
        if apply:
            store_bond_order_inference_report(mol, report)
        return report

    distance_candidates = tuple(_iter_bond_candidates(mol, preserve_explicit=bool(preserve_explicit)))
    aromatic_candidates = _apply_aromatic_distance_candidates(distance_candidates)
    candidates, valence_warnings = _apply_valence_constraints(mol, aromatic_candidates)
    aromatic_count = sum(1 for candidate in candidates if int(candidate.proposed_order) == AROMATIC_BOND_ORDER)
    aromatic_warnings = (f"aromatic_bonds_detected:{aromatic_count}",) if aromatic_count else ()
    warnings = tuple(aromatic_warnings) + tuple(valence_warnings)
    changed_count = sum(1 for c in candidates if int(c.current_order) != int(c.proposed_order))
    ambiguous_count = sum(1 for c in candidates if bool(c.ambiguous))
    skipped_count = sum(1 for c in candidates if bool(c.skipped))
    report = BondOrderInferenceReport(
        method=DEFAULT_BOND_ORDER_INFERENCE_METHOD,
        mode=normalized_mode,
        applied=bool(apply),
        changed_count=int(changed_count),
        ambiguous_count=int(ambiguous_count),
        skipped_count=int(skipped_count),
        candidates=candidates,
        warnings=warnings,
    )

    if apply:
        for candidate in candidates:
            if 0 <= candidate.bond_index < len(mol.bonds):
                mol.bonds[candidate.bond_index].order = int(candidate.proposed_order)
        _store_aromatic_metadata_if_applied(mol, candidates)
        store_bond_order_inference_report(mol, report)
    return report


def store_bond_order_inference_report(mol: Molecule, report: BondOrderInferenceReport) -> None:
    """Store a stable, JSON-like inference summary in ``mol.metadata``."""
    if not isinstance(getattr(mol, "metadata", None), dict):
        mol.metadata = {}
    mol.metadata[BOND_ORDER_INFERENCE_SUMMARY_KEY] = report.summary_metadata()
    mol.metadata[BOND_ORDER_INFERENCE_DETAILS_KEY] = report.details_metadata()


__all__ = [
    "BOND_ORDER_INFERENCE_DETAILS_KEY",
    "BOND_ORDER_INFERENCE_SUMMARY_KEY",
    "BOND_ORDER_INFERENCE_PENDING_KEY",
    "BOND_ORDER_INFERENCE_DEFERRED_ATOM_THRESHOLD",
    "BOND_ORDER_INFERENCE_DEFERRED_BOND_THRESHOLD",
    "BondLengthReference",
    "BondOrderCandidate",
    "BondOrderInferenceReport",
    "DEFAULT_BOND_ORDER_INFERENCE_METHOD",
    "DEFAULT_BOND_ORDER_INFERENCE_MODE",
    "infer_bond_orders",
    "store_bond_order_inference_report",
    "AUTO_BOND_ORDER_INFERENCE_SOURCE_FORMATS",
    "apply_auto_bond_order_inference",
    "apply_auto_bond_order_inference_if_needed",
    "has_applied_bond_order_inference_report",
    "has_explicit_bond_order_information",
    "mark_explicit_bond_orders",
    "mark_inferred_bond_connectivity",
    "molecule_all_bonds_are_single",
    "normalize_inference_mode",
    "should_auto_infer_bond_orders",
    "should_defer_bond_order_inference",
    "mark_bond_order_inference_pending",
]
