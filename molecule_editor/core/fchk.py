from __future__ import annotations

import math
import re
from molecule_editor.core.startup_trace import startup_duration, startup_span, startup_timer, startup_traced

_FCHK_IMPORT_STARTED = startup_timer()
from dataclasses import dataclass
from pathlib import Path
from collections.abc import MutableMapping
from typing import TYPE_CHECKING, Any, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple


from molecule_editor.config.constants import BOHR_TO_ANGSTROM, MAX_ATOMS
from molecule_editor.core.performance import perf_event, perf_span

if TYPE_CHECKING:
    from molecule_editor.core.document_options import DocumentLoadOptions
    from molecule_editor.core.models import Molecule

startup_duration("fchk.import_reader_core", _FCHK_IMPORT_STARTED, module=__name__)
# Legacy alias retained for schema-v4 profile comparability. No rendering
# dependency is imported by this module in beta 1.2.16.
startup_duration(
    "fchk.import_rendering_helpers",
    _FCHK_IMPORT_STARTED,
    module=__name__,
    rendering_dependencies_loaded=False,
    legacy_alias=True,
)

_ATOMIC_NUMBER_TO_SYMBOL = [
    "",
    'H', 'He', 'Li', 'Be', 'B', 'C', 'N', 'O', 'F', 'Ne', 'Na', 'Mg', 'Al', 'Si', 'P', 'S', 'Cl', 'Ar',
    'K', 'Ca', 'Sc', 'Ti', 'V', 'Cr', 'Mn', 'Fe', 'Co', 'Ni', 'Cu', 'Zn', 'Ga', 'Ge', 'As', 'Se', 'Br', 'Kr',
    'Rb', 'Sr', 'Y', 'Zr', 'Nb', 'Mo', 'Tc', 'Ru', 'Rh', 'Pd', 'Ag', 'Cd', 'In', 'Sn', 'Sb', 'Te', 'I', 'Xe',
    'Cs', 'Ba', 'La', 'Ce', 'Pr', 'Nd', 'Pm', 'Sm', 'Eu', 'Gd', 'Tb', 'Dy', 'Ho', 'Er', 'Tm', 'Yb', 'Lu', 'Hf',
    'Ta', 'W', 'Re', 'Os', 'Ir', 'Pt', 'Au', 'Hg', 'Tl', 'Pb', 'Bi', 'Po', 'At', 'Rn', 'Fr', 'Ra', 'Ac', 'Th',
    'Pa', 'U', 'Np', 'Pu', 'Am', 'Cm', 'Bk', 'Cf', 'Es', 'Fm', 'Md', 'No', 'Lr', 'Rf', 'Db', 'Sg', 'Bh', 'Hs',
    'Mt', 'Ds', 'Rg', 'Cn', 'Nh', 'Fl', 'Mc', 'Lv', 'Ts', 'Og',
]

_HEADER_RE = re.compile(r"^(?P<label>.+?)\s+(?P<dtype>[IRCLH])\s+(?:(?:N=\s*(?P<count>\d+))|(?P<value>.*))$")
_HEADER_BYTES_RE = re.compile(
    rb"(?m)^(?P<label>.+?)\s+(?P<dtype>[IRCLH])\s+(?:(?:N=\s*(?P<count>\d+))|(?P<value>[^\r\n]*))\r?$"
)
_HARTREE_TO_EV = 27.211386245988

# The initial geometry pass is allowed to walk through small basis arrays, but
# it stops before the first payload that can dominate large FCHK startup.  The
# stopped field and all following fields are indexed only on first demand.
_FCHK_INITIAL_STOP_ARRAY_FIELDS = {
    "Alpha MO coefficients",
    "Beta MO coefficients",
    "Total SCF Density",
    "Spin SCF Density",
    "SCF Density",
    "Total CI Density",
    "Spin CI Density",
    "Cartesian Force Constants",
}


# Geometry-first parsing keeps only the arrays required for the first molecular
# display and the lightweight orbital list.  Every other array is indexed and
# materialized only when a downstream analysis actually asks for it.
_FCHK_GEOMETRY_EAGER_ARRAY_FIELDS = {
    "Atomic numbers",
    "Nuclear charges",
    "Current cartesian coordinates",
    "Mulliken Charges",
    "ESP Charges",
    "APT Charges",
    "NPA Charges",
    "Natural Charges",
    "Dipole Moment",
    "Dipole moment",
    "Alpha Orbital Energies",
    "Beta Orbital Energies",
}

# Retained as a public implementation detail for older tests/extensions.  The
# geometry-first policy now defers all arrays outside the eager set above.
_FCHK_CHARGE_POPULATION_FIELDS = (
    ("Mulliken", "Mulliken charges", ("Mulliken Charges",)),
    ("ESP", "ESP charges", ("ESP Charges",)),
    ("APT", "APT charges", ("APT Charges",)),
    ("NPA", "NPA charges", ("NPA Charges", "Natural Charges")),
)


_FCHK_LAZY_ARRAY_FIELDS = {
    "Alpha MO coefficients",
    "Beta MO coefficients",
    "Total SCF Density",
    "Spin SCF Density",
    "SCF Density",
    "Total CI Density",
    "Spin CI Density",
    "Cartesian Force Constants",
    "Primitive exponents",
    "Contraction coefficients",
    "P(S=P) Contraction coefficients",
    "Coordinates of each shell",
    "Shell types",
    "Number of primitives per shell",
    "Shell to atom map",
}


@dataclass(frozen=True)
class FchkSourceFingerprint:
    """Source identity used to validate deferred byte offsets."""

    size: int
    mtime_ns: int

    @classmethod
    def capture(cls, path: str) -> "FchkSourceFingerprint":
        source = Path(path)
        try:
            stat = source.stat()
        except FileNotFoundError as exc:
            raise FchkParseError(f"遅延読込元のFCHKファイルが見つかりません: {source}") from exc
        return cls(size=int(stat.st_size), mtime_ns=int(stat.st_mtime_ns))


@dataclass(frozen=True)
class FchkDeferredArraySpec:
    """Byte-range metadata for a deferred FCHK array field."""

    dtype: str
    count: int
    start_line: int = -1
    end_line: int = -1
    start_offset: int = -1
    end_offset: int = -1


def _read_deferred_fchk_array(
    path: str,
    spec: FchkDeferredArraySpec,
    *,
    token_start: int = 0,
    token_count: Optional[int] = None,
) -> List[Any]:
    """Read one deferred FCHK array, or a contiguous token slice."""

    start_token = max(0, int(token_start or 0))
    available = max(0, int(spec.count) - start_token)
    wanted = available if token_count is None else max(0, min(int(token_count), available))
    if wanted <= 0:
        return []

    source = Path(path)
    if int(spec.start_offset) >= 0 and int(spec.end_offset) >= int(spec.start_offset):
        with source.open("rb") as handle:
            handle.seek(int(spec.start_offset))
            payload = handle.read(int(spec.end_offset) - int(spec.start_offset))
        raw_tokens = payload.split()
        selected = raw_tokens[start_token:start_token + wanted]
        tokens = [token.decode("ascii", errors="replace") for token in selected]
        location = f"byte {spec.start_offset}-{spec.end_offset}"
    else:
        tokens: List[str] = []
        seen = 0
        with source.open("r", encoding="utf-8", errors="replace") as handle:
            for line_no, line in enumerate(handle):
                if line_no < int(spec.start_line):
                    continue
                if line_no >= int(spec.end_line):
                    break
                parts = line.strip().split()
                if not parts:
                    continue
                next_seen = seen + len(parts)
                if next_seen <= start_token:
                    seen = next_seen
                    continue
                local_start = max(0, start_token - seen)
                tokens.extend(parts[local_start:local_start + max(0, wanted - len(tokens))])
                seen = next_seen
                if len(tokens) >= wanted:
                    break
        location = f"line {spec.start_line + 1}-{spec.end_line}"

    if len(tokens) < wanted:
        raise FchkParseError(
            f"FCHKフィールドの値が不足しています: {len(tokens)} / {wanted} ({location})"
        )
    return _parse_array(spec.dtype, tokens)


class FchkLazyFields(MutableMapping[str, Any]):
    """Mapping that separates geometry readiness from the full FCHK index.

    beta 1.2.23 no longer scans the complete file before the first structure is
    returned.  The initial pass materializes geometry and lightweight orbital
    metadata, records offsets for small skipped arrays, and stops before the
    first large MO/density/Hessian payload.  A complete header/offset index is
    built once, on demand, when a downstream feature asks for a field beyond
    that boundary.
    """

    def __init__(
        self,
        path: str,
        eager_fields: Dict[str, Any],
        deferred_labels: Iterable[str] = (),
        deferred_index: Optional[Dict[str, FchkDeferredArraySpec]] = None,
        *,
        full_index_ready: bool = True,
        initial_scan_end_offset: int = -1,
        initial_scan_complete: bool = True,
    ) -> None:
        self.path = str(path)
        self._fields: Dict[str, Any] = dict(eager_fields)
        self._deferred_labels = {str(x) for x in deferred_labels}
        self._deferred_index: Dict[str, FchkDeferredArraySpec] = dict(deferred_index or {})
        self._slice_cache: Dict[tuple[str, int, int], List[Any]] = {}
        self._full_index_ready = bool(full_index_ready)
        self._initial_scan_complete = bool(initial_scan_complete)
        self._initial_scan_end_offset = int(initial_scan_end_offset)
        self._full_index_build_count = 0
        self._loaded_all = bool(self._full_index_ready and not self._deferred_labels)
        self._source_fingerprint = FchkSourceFingerprint.capture(self.path)
        self._stage_metadata_targets: List[Dict[str, Any]] = []

    def _validate_source(self) -> None:
        source = Path(self.path)
        current = FchkSourceFingerprint.capture(self.path)
        if current != self._source_fingerprint:
            raise FchkParseError(
                "遅延読込元のFCHKファイルが変更されています。"
                "ファイルを開き直してからMO/密度データを読み込んでください: "
                f"{source}"
            )

    def validate_source(self) -> None:
        """Raise a clear error when deferred offsets no longer match the file."""

        self._validate_source()

    @property
    def source_fingerprint(self) -> FchkSourceFingerprint:
        return self._source_fingerprint

    @property
    def source_fingerprint_dict(self) -> Dict[str, int]:
        return {
            "size": int(self._source_fingerprint.size),
            "mtime_ns": int(self._source_fingerprint.mtime_ns),
        }

    @property
    def loaded_all(self) -> bool:
        return bool(self._loaded_all)

    @property
    def full_index_ready(self) -> bool:
        return bool(self._full_index_ready)

    @property
    def full_index_pending(self) -> bool:
        return not self._full_index_ready

    @property
    def full_index_build_count(self) -> int:
        return int(self._full_index_build_count)

    @property
    def initial_scan_complete(self) -> bool:
        return bool(self._initial_scan_complete)

    @property
    def initial_scan_end_offset(self) -> int:
        return int(self._initial_scan_end_offset)

    @property
    def deferred_label_hints(self) -> tuple[str, ...]:
        labels = set(self._deferred_labels)
        if self.full_index_pending:
            labels.update(_FCHK_LAZY_ARRAY_FIELDS)
            labels.update(_FCHK_INITIAL_STOP_ARRAY_FIELDS)
        return tuple(sorted(labels))

    @property
    def deferred_labels(self) -> tuple[str, ...]:
        # This property historically represented the complete set. Preserve
        # that contract for tests/extensions; querying it is itself a request
        # for full field metadata and may therefore build the index.
        self._ensure_full_index()
        return tuple(sorted(self._deferred_labels))

    @property
    def deferred_index(self) -> Dict[str, FchkDeferredArraySpec]:
        self._ensure_full_index()
        return dict(self._deferred_index)

    def get_initial(self, key: str, default: Any = None) -> Any:
        """Return only data materialized by the initial geometry pass."""

        return self._fields.get(str(key), default)

    def initial_field_count(self) -> int:
        return len(self._fields) + len(self._deferred_labels)

    def may_have_deferred_field(self, key: str) -> bool:
        label = str(key)
        if label in self._deferred_labels:
            return True
        if self.full_index_pending and (
            label in _FCHK_LAZY_ARRAY_FIELDS or label in _FCHK_INITIAL_STOP_ARRAY_FIELDS
        ):
            return True
        return False

    def bind_stage_metadata(self, metadata: Dict[str, Any]) -> None:
        if not any(target is metadata for target in self._stage_metadata_targets):
            self._stage_metadata_targets.append(metadata)
        self._sync_stage_metadata()

    def _sync_stage_metadata(self) -> None:
        for metadata in tuple(self._stage_metadata_targets):
            metadata["fchk_geometry_ready"] = True
            metadata["fchk_full_index_pending"] = self.full_index_pending
            metadata["fchk_full_index_ready"] = self.full_index_ready
            metadata["fchk_full_index_build_count"] = self.full_index_build_count
            metadata["source_fingerprint"] = self.source_fingerprint_dict
            metadata["lazy_deferred_fields"] = self.deferred_label_hints

    def _mark_loaded_if_complete(self) -> None:
        if self._full_index_ready and not self._deferred_labels:
            self._loaded_all = True
        self._sync_stage_metadata()

    def _ensure_full_index(self) -> None:
        if self._full_index_ready:
            return
        self._validate_source()
        with perf_span("core.fchk.lazy_fields.build_full_index", path=self.path):
            scalar_fields, array_specs, line_count = _build_fchk_full_index(self.path)
        self._fields.update({key: value for key, value in scalar_fields.items() if key not in self._fields})
        for label, spec in array_specs.items():
            if label in self._fields:
                continue
            self._deferred_index[label] = spec
            self._deferred_labels.add(label)
        # Remove speculative/incomplete entries that do not exist in the
        # completed index while retaining already loaded eager arrays.
        actual_labels = set(array_specs)
        self._deferred_labels.intersection_update(actual_labels)
        self._deferred_index = {
            label: spec for label, spec in self._deferred_index.items() if label in actual_labels
        }
        self._full_index_ready = True
        self._initial_scan_complete = True
        self._full_index_build_count += 1
        self._loaded_all = not self._deferred_labels
        self._sync_stage_metadata()
        perf_event(
            "core.fchk.lazy_fields.full_index_ready",
            path=self.path,
            field_count=len(self._fields) + len(self._deferred_labels),
            deferred_count=len(self._deferred_labels),
            line_count=line_count,
        )

    def ensure_full_index(self) -> None:
        """Build the complete field offset index without materializing arrays."""

        self._ensure_full_index()

    def _load_field(self, key: str) -> None:
        label = str(key)
        if label in self._fields:
            return
        spec = self._deferred_index.get(label)
        if self.full_index_pending and (
            spec is None or int(spec.end_offset) < int(spec.start_offset)
        ):
            self._ensure_full_index()
            spec = self._deferred_index.get(label)
        elif self.full_index_pending and label not in self._deferred_labels:
            self._ensure_full_index()
            spec = self._deferred_index.get(label)
        if label not in self._deferred_labels or spec is None:
            return
        self._validate_source()
        with perf_span("core.fchk.lazy_fields.load_field", path=self.path, field=label, count=spec.count):
            self._fields[label] = _read_deferred_fchk_array(self.path, spec)
        self._deferred_labels.discard(label)
        self._slice_cache = {cache_key: value for cache_key, value in self._slice_cache.items() if cache_key[0] != label}
        self._mark_loaded_if_complete()
        perf_event(
            "core.fchk.lazy_fields.field_loaded",
            path=self.path,
            field=label,
            remaining=len(self._deferred_labels),
        )

    def _load_all(self) -> None:
        if self._loaded_all:
            return
        self._validate_source()
        self._ensure_full_index()
        with perf_span("core.fchk.lazy_fields.load_all", path=self.path, deferred_count=len(self._deferred_labels)):
            for label in list(sorted(self._deferred_labels)):
                self._load_field(label)
        self._loaded_all = True
        self._sync_stage_metadata()
        perf_event("core.fchk.lazy_fields.loaded", path=self.path, field_count=len(self._fields))

    def get_array_slice(self, key: str, start: int, length: int) -> List[Any]:
        """Return a contiguous slice from an array field without loading it all."""

        label = str(key)
        offset = max(0, int(start or 0))
        count = max(0, int(length or 0))
        if count <= 0:
            return []
        if label in self._fields:
            values = self._fields.get(label) or []
            return list(values[offset:offset + count])
        spec = self._deferred_index.get(label)
        if self.full_index_pending and (
            spec is None or int(spec.end_offset) < int(spec.start_offset)
        ):
            self._ensure_full_index()
            spec = self._deferred_index.get(label)
        if label not in self._deferred_labels or spec is None:
            return []
        self._validate_source()
        cache_key = (label, offset, count)
        if cache_key in self._slice_cache:
            return list(self._slice_cache[cache_key])
        with perf_span("core.fchk.lazy_fields.load_slice", path=self.path, field=label, start=offset, length=count):
            values = _read_deferred_fchk_array(self.path, spec, token_start=offset, token_count=count)
        self._slice_cache[cache_key] = list(values)
        perf_event("core.fchk.lazy_fields.slice_loaded", path=self.path, field=label, start=offset, length=count)
        return list(values)

    def __getitem__(self, key: str) -> Any:
        label = str(key)
        if label not in self._fields:
            self._load_field(label)
        return self._fields[label]

    def __setitem__(self, key: str, value: Any) -> None:
        label = str(key)
        self._fields[label] = value
        self._deferred_labels.discard(label)
        self._slice_cache = {cache_key: item for cache_key, item in self._slice_cache.items() if cache_key[0] != label}
        self._mark_loaded_if_complete()

    def __delitem__(self, key: str) -> None:
        label = str(key)
        if label not in self._fields:
            self._load_field(label)
        del self._fields[label]
        self._deferred_labels.discard(label)
        self._slice_cache = {cache_key: item for cache_key, item in self._slice_cache.items() if cache_key[0] != label}
        self._mark_loaded_if_complete()

    def __iter__(self) -> Iterator[str]:
        self._ensure_full_index()
        seen = set(self._fields)
        yield from self._fields
        for key in sorted(self._deferred_labels):
            if key not in seen:
                yield key

    def __len__(self) -> int:
        self._ensure_full_index()
        return len(set(self._fields).union(self._deferred_labels))

    def __contains__(self, key: object) -> bool:
        label = str(key)
        if label in self._fields or label in self._deferred_labels:
            return True
        self._ensure_full_index()
        return label in self._fields or label in self._deferred_labels

    def get(self, key: str, default: Any = None) -> Any:
        label = str(key)
        if label not in self._fields:
            self._load_field(label)
        return self._fields.get(label, default)

    def eager_field_count(self) -> int:
        return len(self._fields)

    def as_eager_dict(self) -> Dict[str, Any]:
        self._load_all()
        return dict(self._fields)


class FchkParseError(ValueError):
    pass


def _symbol_from_atomic_number(number: int) -> str:
    return _ATOMIC_NUMBER_TO_SYMBOL[number] if 0 < number < len(_ATOMIC_NUMBER_TO_SYMBOL) else "X"


def _to_float(token: str) -> float:
    return float(token.replace("D", "E").replace("d", "e"))


def _to_int(token: str) -> int:
    return int(float(token.replace("D", "E").replace("d", "e")))


def _parse_scalar(dtype: str, raw_value: str) -> Any:
    value = (raw_value or "").strip()
    if dtype == "I":
        return _to_int(value)
    if dtype == "R":
        return _to_float(value)
    if dtype == "L":
        return value[:1].upper() in {"T", "1", "Y"}
    return value


def _parse_array(dtype: str, tokens: Sequence[str]) -> List[Any]:
    if dtype == "I":
        return [_to_int(t) for t in tokens]
    if dtype == "R":
        return [_to_float(t) for t in tokens]
    if dtype == "L":
        return [t[:1].upper() in {"T", "1", "Y"} for t in tokens]
    return list(tokens)


def _after_header_line(data: bytes, position: int) -> int:
    if data[position:position + 2] == b"\r\n":
        return position + 2
    if data[position:position + 1] in {b"\r", b"\n"}:
        return position + 1
    return position


def _decode_fchk_header(line: bytes) -> Optional[re.Match[str]]:
    text = line.decode("utf-8", errors="replace").rstrip("\r\n")
    return _HEADER_RE.match(text)


def _read_stream_array(
    handle: Any,
    *,
    label: str,
    dtype: str,
    count: int,
    materialize: bool,
) -> tuple[List[Any], int, int]:
    tokens: List[str] = []
    token_count = 0
    line_count = 0
    while token_count < count:
        line = handle.readline()
        if not line:
            raise FchkParseError(
                f"FCHKフィールド {label!r} の値が不足しています: {token_count} / {count}"
            )
        line_count += 1
        raw_tokens = line.split()
        token_count += len(raw_tokens)
        if materialize:
            remaining = max(0, count - len(tokens))
            tokens.extend(token.decode("ascii", errors="replace") for token in raw_tokens[:remaining])
    if materialize:
        try:
            values = _parse_array(dtype, tokens[:count])
        except Exception as exc:
            raise FchkParseError(f"FCHKフィールド {label!r} の変換に失敗しました。") from exc
    else:
        values = []
    return values, int(handle.tell()), line_count


def _geometry_core_ready(fields: Dict[str, Any]) -> bool:
    try:
        n_atoms = int(fields.get("Number of atoms") or 0)
    except Exception:
        n_atoms = 0
    atomic_numbers = fields.get("Atomic numbers") or fields.get("Nuclear charges") or []
    coordinates = fields.get("Current cartesian coordinates") or []
    return bool(
        n_atoms > 0
        and len(atomic_numbers) >= n_atoms
        and len(coordinates) >= n_atoms * 3
    )


def _parse_fchk_fields_geometry_first(path: str) -> Tuple[str, str, FchkLazyFields]:
    source = Path(path)
    read_started = startup_timer()
    try:
        handle = source.open("rb")
    except FileNotFoundError as exc:
        raise FchkParseError(f"FCHKファイルが見つかりません: {source}") from exc

    with handle:
        first_line = handle.readline()
        if not first_line:
            raise FchkParseError("FCHKファイルが空です。")
        second_line = handle.readline()
        title = first_line.decode("utf-8", errors="replace").strip() or source.stem
        route = second_line.decode("utf-8", errors="replace").strip() if second_line else ""
        startup_duration(
            "fchk.read_text",
            read_started,
            path=str(path),
            byte_count=int(handle.tell()),
            geometry_first=True,
            full_file_read=False,
        )

        fields: Dict[str, Any] = {}
        deferred_labels: set[str] = set()
        deferred_specs: Dict[str, FchkDeferredArraySpec] = {}
        scan_started = startup_timer()
        line_count = 2 if second_line else 1
        stopped_before_heavy_payload = False
        initial_scan_end_offset = int(handle.tell())

        while True:
            line = handle.readline()
            if not line:
                initial_scan_end_offset = int(handle.tell())
                break
            line_count += 1
            match = _decode_fchk_header(line)
            if match is None:
                # Outside an array, malformed/orphan lines are ignored for
                # compatibility with older permissive parsing.
                continue

            label = match.group("label").strip()
            dtype = match.group("dtype")
            count_raw = match.group("count")
            if count_raw is None:
                raw_value = match.group("value") or ""
                try:
                    fields[label] = _parse_scalar(dtype, raw_value)
                except Exception:
                    fields[label] = raw_value.strip()
                initial_scan_end_offset = int(handle.tell())
                continue

            count = int(count_raw)
            data_start = int(handle.tell())
            if label in _FCHK_INITIAL_STOP_ARRAY_FIELDS and _geometry_core_ready(fields):
                deferred_labels.add(label)
                deferred_specs[label] = FchkDeferredArraySpec(
                    dtype=dtype,
                    count=count,
                    start_offset=data_start,
                    end_offset=-1,
                )
                stopped_before_heavy_payload = True
                initial_scan_end_offset = data_start
                break

            materialize = label in _FCHK_GEOMETRY_EAGER_ARRAY_FIELDS
            values, data_end, consumed_lines = _read_stream_array(
                handle,
                label=label,
                dtype=dtype,
                count=count,
                materialize=materialize,
            )
            line_count += consumed_lines
            if materialize:
                fields[label] = values
            else:
                deferred_labels.add(label)
                deferred_specs[label] = FchkDeferredArraySpec(
                    dtype=dtype,
                    count=count,
                    start_offset=data_start,
                    end_offset=data_end,
                )
            initial_scan_end_offset = data_end

    startup_duration(
        "fchk.scan_fields",
        scan_started,
        path=str(path),
        line_count=line_count,
        field_count=len(fields) + len(deferred_specs),
        deferred_field_count=len(deferred_specs),
        geometry_first=True,
        byte_index=True,
        full_index_pending=bool(stopped_before_heavy_payload),
        initial_scan_end_offset=initial_scan_end_offset,
        source_size=source.stat().st_size,
    )
    perf_event(
        "core.fchk.parse_fields.geometry_ready",
        path=str(path),
        eager_field_count=len(fields),
        known_deferred_labels=sorted(deferred_labels),
        full_index_pending=bool(stopped_before_heavy_payload),
        initial_scan_end_offset=initial_scan_end_offset,
    )
    return title, route, FchkLazyFields(
        str(path),
        fields,
        deferred_labels,
        deferred_specs,
        full_index_ready=not stopped_before_heavy_payload,
        initial_scan_end_offset=initial_scan_end_offset,
        initial_scan_complete=not stopped_before_heavy_payload,
    )


def _build_fchk_full_index(
    path: str,
) -> tuple[Dict[str, Any], Dict[str, FchkDeferredArraySpec], int]:
    """Scan FCHK headers and byte ranges without materializing array values."""

    source = Path(path)
    started = startup_timer()
    scalar_fields: Dict[str, Any] = {}
    array_specs: Dict[str, FchkDeferredArraySpec] = {}
    pending: Optional[tuple[str, str, int, int]] = None
    line_count = 0
    try:
        handle = source.open("rb")
    except FileNotFoundError as exc:
        raise FchkParseError(f"遅延読込元のFCHKファイルが見つかりません: {source}") from exc

    with handle:
        # title and route
        if handle.readline():
            line_count += 1
        if handle.readline():
            line_count += 1
        while True:
            line_start = int(handle.tell())
            line = handle.readline()
            if not line:
                eof = int(handle.tell())
                if pending is not None:
                    label, dtype, count, data_start = pending
                    array_specs[label] = FchkDeferredArraySpec(
                        dtype=dtype,
                        count=count,
                        start_offset=data_start,
                        end_offset=eof,
                    )
                break
            line_count += 1
            match = _decode_fchk_header(line)
            if match is None:
                continue
            if pending is not None:
                previous_label, previous_dtype, previous_count, previous_start = pending
                array_specs[previous_label] = FchkDeferredArraySpec(
                    dtype=previous_dtype,
                    count=previous_count,
                    start_offset=previous_start,
                    end_offset=line_start,
                )
                pending = None

            label = match.group("label").strip()
            dtype = match.group("dtype")
            count_raw = match.group("count")
            if count_raw is None:
                raw_value = match.group("value") or ""
                try:
                    scalar_fields[label] = _parse_scalar(dtype, raw_value)
                except Exception:
                    scalar_fields[label] = raw_value.strip()
            else:
                pending = (label, dtype, int(count_raw), int(handle.tell()))

    startup_duration(
        "fchk.full_index_scan",
        started,
        path=str(path),
        line_count=line_count,
        scalar_field_count=len(scalar_fields),
        array_field_count=len(array_specs),
        byte_count=source.stat().st_size,
    )
    return scalar_fields, array_specs, line_count


def _parse_fchk_fields_eager(path: str) -> Tuple[str, str, Dict[str, Any]]:
    source = Path(path)
    read_started = startup_timer()
    try:
        data = source.read_bytes()
    except FileNotFoundError as exc:
        raise FchkParseError(f"FCHKファイルが見つかりません: {source}") from exc
    if not data:
        raise FchkParseError("FCHKファイルが空です。")
    startup_duration("fchk.read_text", read_started, path=str(path), byte_count=len(data), geometry_first=False)

    first_end = data.find(b"\n")
    if first_end < 0:
        title = data.decode("utf-8", errors="replace").strip() or source.stem
        route = ""
        field_start = len(data)
    else:
        title = data[:first_end].decode("utf-8", errors="replace").strip() or source.stem
        second_start = first_end + 1
        second_end = data.find(b"\n", second_start)
        if second_end < 0:
            second_end = len(data)
            field_start = second_end
        else:
            field_start = second_end + 1
        route = data[second_start:second_end].decode("utf-8", errors="replace").strip()

    fields: Dict[str, Any] = {}
    field_scan_started = startup_timer()
    matches = list(_HEADER_BYTES_RE.finditer(data, field_start))
    for index, match in enumerate(matches):
        label = match.group("label").decode("utf-8", errors="replace").strip()
        dtype = match.group("dtype").decode("ascii")
        count_raw = match.group("count")
        if count_raw is None:
            raw_value = (match.group("value") or b"").decode("utf-8", errors="replace")
            try:
                fields[label] = _parse_scalar(dtype, raw_value)
            except Exception:
                fields[label] = raw_value.strip()
            continue
        count = int(count_raw)
        data_start = _after_header_line(data, match.end())
        data_end = matches[index + 1].start() if index + 1 < len(matches) else len(data)
        raw_tokens = data[data_start:data_end].split()
        if len(raw_tokens) < count:
            raise FchkParseError(f"FCHKフィールド {label!r} の値が不足しています: {len(raw_tokens)} / {count}")
        tokens = [token.decode("ascii", errors="replace") for token in raw_tokens[:count]]
        try:
            fields[label] = _parse_array(dtype, tokens)
        except Exception as exc:
            raise FchkParseError(f"FCHKフィールド {label!r} の変換に失敗しました。") from exc

    startup_duration(
        "fchk.scan_fields",
        field_scan_started,
        path=str(path),
        line_count=data.count(b"\n") + 1,
        field_count=len(fields),
        deferred_field_count=0,
        geometry_first=False,
        byte_index=False,
        full_index_pending=False,
    )
    return title, route, fields


def _parse_fchk_fields(path: str, *, lazy_heavy_arrays: bool = False) -> Tuple[str, str, MutableMapping[str, Any]]:
    if lazy_heavy_arrays:
        return _parse_fchk_fields_geometry_first(path)
    return _parse_fchk_fields_eager(path)

def _field_value(
    fields: MutableMapping[str, Any],
    name: str,
    default: Any = None,
    *,
    initial_only: bool = False,
) -> Any:
    if initial_only and isinstance(fields, FchkLazyFields):
        return fields.get_initial(name, default)
    return fields.get(name, default)


def _get_int(
    fields: MutableMapping[str, Any],
    name: str,
    default: int = 0,
    *,
    initial_only: bool = False,
) -> int:
    value = _field_value(fields, name, default, initial_only=initial_only)
    try:
        return int(value)
    except Exception:
        return default


def _get_float(
    fields: MutableMapping[str, Any],
    name: str,
    default: Optional[float] = None,
    *,
    initial_only: bool = False,
) -> Optional[float]:
    value = _field_value(fields, name, default, initial_only=initial_only)
    if value is None:
        return None
    try:
        return float(value)
    except Exception:
        return default


def _list_float(
    fields: MutableMapping[str, Any],
    name: str,
    *,
    initial_only: bool = False,
) -> List[float]:
    value = _field_value(fields, name, [], initial_only=initial_only) or []
    return [float(x) for x in value]


def _list_int(
    fields: MutableMapping[str, Any],
    name: str,
    *,
    initial_only: bool = False,
) -> List[int]:
    value = _field_value(fields, name, [], initial_only=initial_only) or []
    return [int(x) for x in value]


def _basis_function_counts(shell_types: Sequence[int]) -> List[int]:
    """Return a practical per-shell AO count for common Gaussian FCHK shell codes.

    This is stored for future exact GTO evaluation.  The current preview renderer
    is intentionally approximate and does not depend on full basis evaluation.
    """
    counts: List[int] = []
    for shell_type in shell_types:
        st = int(shell_type)
        if st == 0:  # S
            counts.append(1)
        elif st == 1:  # P
            counts.append(3)
        elif st == -1:  # SP
            counts.append(4)
        elif abs(st) == 2:  # D, 5D or 6D depending sign/convention
            counts.append(5 if st < 0 else 6)
        elif abs(st) == 3:
            counts.append(7 if st < 0 else 10)
        elif abs(st) == 4:
            counts.append(9 if st < 0 else 15)
        elif abs(st) == 5:
            counts.append(11 if st < 0 else 21)
        else:
            counts.append(max(1, 2 * abs(st) + 1))
    return counts


def _rank_label(index: int, homo_index: int) -> str:
    if homo_index <= 0:
        return f"MO {index}"
    if index == homo_index:
        return "HOMO"
    if index < homo_index:
        return f"HOMO-{homo_index - index}"
    if index == homo_index + 1:
        return "LUMO"
    return f"LUMO+{index - homo_index - 1}"


def _make_orbital_records(
    fields: MutableMapping[str, Any],
    *,
    initial_only: bool = False,
) -> List[Dict[str, Any]]:
    n_alpha = _get_int(fields, "Number of alpha electrons", 0, initial_only=initial_only)
    n_beta = _get_int(fields, "Number of beta electrons", 0, initial_only=initial_only)
    n_basis = _get_int(fields, "Number of basis functions", 0, initial_only=initial_only)
    alpha_energies = _list_float(fields, "Alpha Orbital Energies", initial_only=initial_only)
    beta_energies = _list_float(fields, "Beta Orbital Energies", initial_only=initial_only)
    records: List[Dict[str, Any]] = []

    if alpha_energies and not beta_energies:
        homo = max(n_alpha, n_beta, min(len(alpha_energies), (n_alpha + n_beta + 1) // 2))
        paired = min(n_alpha, n_beta)
        singly = max(n_alpha, n_beta)
        for i, energy in enumerate(alpha_energies, start=1):
            occupation = 2.0 if i <= paired else (1.0 if i <= singly else 0.0)
            rank = _rank_label(i, homo)
            records.append({
                "spin": "Restricted",
                "spin_label": "制限",
                "index": i,
                "rank": rank,
                "occupation": occupation,
                "energy_hartree": float(energy),
                "energy_ev": float(energy) * _HARTREE_TO_EV,
                "coefficient_field": "Alpha MO coefficients",
                "coeff_offset": (i - 1) * n_basis if n_basis else None,
                "coeff_length": n_basis or None,
                "is_placeholder_drawable": True,
            })
        return records

    for spin, label, energies, electrons, coeff_field in (
        ("Alpha", "α", alpha_energies, n_alpha, "Alpha MO coefficients"),
        ("Beta", "β", beta_energies, n_beta, "Beta MO coefficients"),
    ):
        if not energies:
            continue
        homo = max(0, min(int(electrons), len(energies)))
        for i, energy in enumerate(energies, start=1):
            rank = _rank_label(i, homo)
            records.append({
                "spin": spin,
                "spin_label": label,
                "index": i,
                "rank": f"{label}-{rank}",
                "occupation": 1.0 if i <= electrons else 0.0,
                "energy_hartree": float(energy),
                "energy_ev": float(energy) * _HARTREE_TO_EV,
                "coefficient_field": coeff_field,
                "coeff_offset": (i - 1) * n_basis if n_basis else None,
                "coeff_length": n_basis or None,
                "is_placeholder_drawable": True,
            })
    return records


def _extract_atom_weights_from_coefficients(mol: Molecule, orbital: Dict[str, Any]) -> Optional[List[float]]:
    fchk = mol.metadata.get("fchk") or {}
    fields = fchk.get("fields") or {}
    coeff_field = orbital.get("coefficient_field")
    if not coeff_field:
        return None
    n_basis = int(fchk.get("n_basis") or 0)
    offset = orbital.get("coeff_offset")
    if not n_basis or offset is None:
        return None
    try:
        start = int(offset)
        if isinstance(fields, FchkLazyFields):
            raw_vec = fields.get_array_slice(coeff_field, start, n_basis)
        else:
            coeffs = fields.get(coeff_field) or []
            raw_vec = coeffs[start:start + n_basis]
        vec = [float(v) for v in raw_vec]
    except Exception:
        return None
    if len(vec) != n_basis:
        return None

    shell_to_atom = fields.get("Shell to atom map") or []
    shell_types = fields.get("Shell types") or []
    if not shell_to_atom or not shell_types:
        return None
    shell_counts = _basis_function_counts([int(x) for x in shell_types])
    weights = [0.0 for _ in mol.atoms]
    cursor = 0
    for shell_index, n_funcs in enumerate(shell_counts):
        atom_index = int(shell_to_atom[shell_index]) - 1 if shell_index < len(shell_to_atom) else -1
        if 0 <= atom_index < len(weights):
            chunk = vec[cursor:cursor + n_funcs]
            if chunk:
                # Preserve sign using the dominant coefficient and magnitude using
                # RMS.  This gives a stable preview without claiming exact GTO values.
                dominant = max(chunk, key=lambda x: abs(float(x)))
                rms = math.sqrt(sum(float(c) * float(c) for c in chunk) / len(chunk))
                weights[atom_index] += math.copysign(rms, dominant)
        cursor += n_funcs
    if not any(abs(w) > 1.0e-12 for w in weights):
        return None
    return weights



def _field_list_by_names(
    fields: MutableMapping[str, Any],
    names: Sequence[str],
    *,
    initial_only: bool = False,
) -> List[float]:
    for name in names:
        value = _field_value(fields, name, None, initial_only=initial_only)
        if value is None:
            continue
        try:
            return [float(x) for x in value]
        except Exception:
            continue
    return []


def _fchk_charge_populations(
    fields: MutableMapping[str, Any],
    n_atoms: int,
    *,
    initial_only: bool = False,
) -> Dict[str, List[float]]:
    """Return all recognized atomic-charge populations without loading heavy arrays.

    With ``initial_only=True`` this inspects only arrays materialized before the
    geometry-first barrier.  With ``initial_only=False`` a ``FchkLazyFields``
    instance may build its byte-offset index once, but only the small charge
    arrays themselves are materialized; MO coefficients, densities, Hessians,
    and basis arrays remain deferred.
    """

    populations: Dict[str, List[float]] = {}
    for kind, _label, field_names in _FCHK_CHARGE_POPULATION_FIELDS:
        values = _field_list_by_names(fields, field_names, initial_only=initial_only)
        if len(values) >= n_atoms:
            populations[kind] = values[:n_atoms]
    return populations


def _default_fchk_charge_population(
    populations: MutableMapping[str, Sequence[float]],
) -> tuple[str, List[float]]:
    for kind, label, _field_names in _FCHK_CHARGE_POPULATION_FIELDS:
        values = populations.get(kind)
        if values:
            return label, [float(value) for value in values]
    return "", []


def _default_fchk_charge_population_kind(
    populations: MutableMapping[str, Sequence[float]],
) -> str:
    for kind, _label, _field_names in _FCHK_CHARGE_POPULATION_FIELDS:
        if populations.get(kind):
            return kind
    return ""


def _fchk_atom_charges(
    fields: MutableMapping[str, Any],
    n_atoms: int,
    *,
    initial_only: bool = False,
) -> tuple[str, List[float]]:
    """Backward-compatible default charge set used by existing consumers."""

    populations = _fchk_charge_populations(fields, n_atoms, initial_only=initial_only)
    return _default_fchk_charge_population(populations)


def _fchk_dipole_moment(
    fields: MutableMapping[str, Any],
    *,
    initial_only: bool = False,
) -> Optional[dict]:
    values = _field_list_by_names(
        fields,
        ["Dipole Moment", "Dipole moment"],
        initial_only=initial_only,
    )
    if len(values) < 3:
        return None
    # Gaussian fchk stores dipole components in atomic units. Convert to Debye.
    au_to_debye = 2.541746473
    x, y, z = [float(v) * au_to_debye for v in values[:3]]
    total = math.sqrt(x * x + y * y + z * z)
    return {"x": x, "y": y, "z": z, "total": total, "unit": "Debye", "source": "fchk"}


def _text_from_charges(charges: Sequence[float], label: str) -> str:
    if not charges:
        return f"{label or 'Atomic charges'} は検出されませんでした。"
    out = [label or "Atomic charges", "", f"{'Atom':>5s}  {'Charge':>12s}"]
    for i, q in enumerate(charges, start=1):
        out.append(f"{i:5d}  {float(q):12.6f}")
    return "\n".join(out).rstrip()


def _text_from_dipole(moment: Optional[dict]) -> str:
    if not moment:
        return "Dipole moment は検出されませんでした。"
    return (
        "Dipole moment / Debye\n"
        f"  X: {float(moment.get('x', 0.0)): .6f}\n"
        f"  Y: {float(moment.get('y', 0.0)): .6f}\n"
        f"  Z: {float(moment.get('z', 0.0)): .6f}\n"
        f"  Tot: {float(moment.get('total', 0.0)): .6f}"
    )


def resolve_fchk_charge_populations(mol: Molecule) -> Dict[str, List[float]]:
    """Resolve deferred FCHK atomic-charge arrays on explicit analysis demand.

    This intentionally does *not* run during the geometry-first read.  Real
    Gaussian FCHK files often place Mulliken/NPA arrays after the large MO
    coefficient payload.  On first charge-analysis request we build the full
    lightweight field index once and materialize only recognized charge arrays.
    """

    metadata = getattr(mol, "metadata", {}) or {}
    fchk = metadata.get("fchk") or {}
    if not isinstance(fchk, MutableMapping):
        return {}

    existing = fchk.get("charge_populations") or {}
    if bool(fchk.get("charge_populations_resolved")):
        return {
            str(kind): [float(value) for value in values]
            for kind, values in existing.items()
            if isinstance(values, Sequence) and not isinstance(values, (str, bytes, bytearray))
        }

    fields = fchk.get("fields")
    if not isinstance(fields, MutableMapping):
        fchk["charge_populations_pending"] = False
        fchk["charge_populations_resolved"] = True
        return {}

    n_atoms = int(fchk.get("n_atoms") or len(getattr(mol, "atoms", ()) or ()))
    populations = _fchk_charge_populations(fields, n_atoms, initial_only=False)
    charge_label, atom_charges = _default_fchk_charge_population(populations)
    charge_kind = _default_fchk_charge_population_kind(populations)
    summary = _text_from_charges(atom_charges, charge_label)

    fchk["charge_populations"] = populations
    fchk["charge_populations_pending"] = False
    fchk["charge_populations_resolved"] = True
    fchk["charge_population_kind"] = charge_kind
    fchk["charge_population_label"] = charge_label
    fchk["atomic_charges"] = atom_charges
    fchk["charge_population_summary"] = summary

    metadata["charge_populations"] = populations
    metadata["charge_population_kind"] = charge_kind
    # ``mulliken_charges`` historically holds the default atomic-charge set
    # even for FCHK files where ESP/APT/NPA is the only available population.
    # Preserve that contract until the population-selector migration is complete.
    metadata["mulliken_charges"] = atom_charges
    metadata["charge_population_label"] = charge_label
    metadata["charge_population_summary"] = summary

    for index, atom in enumerate(getattr(mol, "atoms", ()) or ()):
        if index < len(atom_charges):
            atom.charge = float(atom_charges[index])

    perf_event(
        "core.fchk.charge_populations.resolved",
        path=str(getattr(mol, "path", "") or ""),
        population_kinds=list(populations),
        population_count=len(populations),
        atom_count=n_atoms,
        full_index_build_count=(fields.full_index_build_count if isinstance(fields, FchkLazyFields) else 0),
    )
    return populations


@startup_traced("fchk.reader_total")
def read_fchk(path: str, options: DocumentLoadOptions | None = None) -> Molecule:
    from molecule_editor.core.document_options import coerce_load_options

    opts = coerce_load_options(options)
    with perf_span("core.fchk.read_fchk", path=str(path)):
        return _read_fchk_impl(path, opts)


def _read_fchk_impl(path: str, options: DocumentLoadOptions | None = None) -> Molecule:
    from molecule_editor.core.bonds import infer_bonds
    from molecule_editor.core.document_options import coerce_load_options
    from molecule_editor.core.documents import DocumentKind, annotate_document_kind
    from molecule_editor.core.models import Atom, Molecule
    from molecule_editor.core.parser_progress import check_parser_cancelled, report_parser_progress

    opts = coerce_load_options(options)
    report_parser_progress(opts, "fchk_parse_fields_start", current=0, total=4, path=str(path), parser="fchk")
    check_parser_cancelled(opts, phase="fchk_parse_fields_start", path=str(path))
    with startup_span("fchk.parse_fields", path=str(path), lazy_heavy_arrays=True):
        with perf_span("core.fchk.parse_fields", path=str(path), lazy_heavy_arrays=True):
            title, route, fields = _parse_fchk_fields(path, lazy_heavy_arrays=True)
    initial_field_count = fields.initial_field_count() if isinstance(fields, FchkLazyFields) else len(fields)
    report_parser_progress(
        opts,
        "fchk_parse_fields_done",
        current=1,
        total=4,
        path=str(path),
        parser="fchk",
        field_count=initial_field_count,
        full_index_pending=bool(isinstance(fields, FchkLazyFields) and fields.full_index_pending),
    )
    check_parser_cancelled(opts, phase="fchk_parse_fields_done", path=str(path))
    geometry_started = startup_timer()
    atomic_numbers = _list_int(fields, "Atomic numbers", initial_only=True)
    coords = _list_float(fields, "Current cartesian coordinates", initial_only=True)
    n_atoms = _get_int(fields, "Number of atoms", len(atomic_numbers), initial_only=True)
    if n_atoms <= 0 and atomic_numbers:
        n_atoms = len(atomic_numbers)
    if n_atoms <= 0:
        raise FchkParseError("FCHKから原子数を検出できませんでした。")
    if n_atoms > MAX_ATOMS:
        raise FchkParseError(f"このエディタは最大 {MAX_ATOMS:,} 原子までです。FCHKには {n_atoms:,} 原子があります。")
    if len(atomic_numbers) < n_atoms:
        nuclear_charges = _list_float(fields, "Nuclear charges", initial_only=True)
        atomic_numbers = [int(round(x)) for x in nuclear_charges[:n_atoms]]
    if len(atomic_numbers) < n_atoms:
        raise FchkParseError("FCHKからAtomic numbersを十分に検出できませんでした。")
    if len(coords) < n_atoms * 3:
        raise FchkParseError("FCHKからCurrent cartesian coordinatesを十分に検出できませんでした。")

    startup_duration(
        "fchk.materialize_geometry", geometry_started, path=str(path), atom_count=n_atoms, coordinate_count=len(coords)
    )
    report_parser_progress(opts, "fchk_build_atoms_start", current=2, total=4, path=str(path), parser="fchk", atom_count=n_atoms)
    atoms: List[Atom] = []
    charges_started = startup_timer()
    charge_populations = _fchk_charge_populations(fields, n_atoms, initial_only=True)
    charge_label, atom_charges = _default_fchk_charge_population(charge_populations)
    charge_kind = _default_fchk_charge_population_kind(charge_populations)
    charge_populations_pending = bool(isinstance(fields, FchkLazyFields) and fields.full_index_pending)
    startup_duration(
        "fchk.materialize_charges", charges_started, path=str(path), atom_count=n_atoms, charge_count=len(atom_charges), label=charge_label
    )
    atom_build_started = startup_timer()
    for i in range(n_atoms):
        symbol = _symbol_from_atomic_number(int(atomic_numbers[i]))
        x = float(coords[3 * i]) * BOHR_TO_ANGSTROM
        y = float(coords[3 * i + 1]) * BOHR_TO_ANGSTROM
        z = float(coords[3 * i + 2]) * BOHR_TO_ANGSTROM
        charge = float(atom_charges[i]) if i < len(atom_charges) else 0.0
        atoms.append(Atom(symbol, x, y, z, charge=charge))

    dipole_moment = _fchk_dipole_moment(fields, initial_only=True)

    mol = Molecule(
        name=Path(path).name,
        path=path,
        atoms=atoms,
        source_format="gaussian_fchk",
        comment=title or Path(path).name,
        read_only=True,
    )
    infer_bonds(mol)
    from molecule_editor.core.bond_order_inference import apply_auto_bond_order_inference, mark_inferred_bond_connectivity

    mark_inferred_bond_connectivity(mol, source="distance")
    apply_auto_bond_order_inference(mol, mode=opts.auto_bond_order_inference)
    startup_duration(
        "fchk.build_atoms_and_bonds",
        atom_build_started,
        path=str(path),
        atom_count=n_atoms,
        bond_count=len(mol.bonds),
    )
    report_parser_progress(opts, "fchk_build_atoms_done", current=3, total=4, path=str(path), parser="fchk", atom_count=n_atoms)
    check_parser_cancelled(opts, phase="fchk_build_orbitals_start", path=str(path))

    with startup_span("fchk.build_orbital_records", path=str(path)):
        with perf_span("core.fchk.build_orbital_records", path=str(path)):
            # Orbital energies and scalar electron/basis counts are part of the
            # geometry-first eager set.  Basis shell arrays remain deferred until
            # exact MO/density evaluation is requested.
            orbitals = _make_orbital_records(fields, initial_only=True)
    basis_details_pending = bool(
        isinstance(fields, FchkLazyFields)
        and any(
            fields.may_have_deferred_field(label)
            for label in (
                "Shell types",
                "Number of primitives per shell",
                "Shell to atom map",
                "Primitive exponents",
                "Contraction coefficients",
                "Coordinates of each shell",
            )
        )
    )
    shell_types: List[int] = []
    # Keep parsed fields in metadata for future exact orbital evaluation.  This
    # can be memory-heavy for very large FCHK files, so the data remains local to
    # the loaded Molecule rather than a global cache.
    lazy_deferred_labels = fields.deferred_label_hints if isinstance(fields, FchkLazyFields) else ()
    metadata_started = startup_timer()
    fchk_metadata = {
        "title": title,
        "route": route,
        "fields": fields,
        "lazy_fields_enabled": isinstance(fields, FchkLazyFields),
        "geometry_first_fields": True,
        "lazy_deferred_fields": lazy_deferred_labels,
        "n_atoms": n_atoms,
        "n_basis": _get_int(fields, "Number of basis functions", 0, initial_only=True),
        "n_independent_functions": _get_int(fields, "Number of independent functions", 0, initial_only=True),
        "n_alpha_electrons": _get_int(fields, "Number of alpha electrons", 0, initial_only=True),
        "n_beta_electrons": _get_int(fields, "Number of beta electrons", 0, initial_only=True),
        "charge": _get_int(fields, "Charge", 0, initial_only=True),
        "multiplicity": _get_int(fields, "Multiplicity", 1, initial_only=True),
        "total_energy_hartree": _get_float(
            fields,
            "Total Energy",
            _get_float(fields, "SCF Energy", initial_only=True),
            initial_only=True,
        ),
        "orbitals": orbitals,
        "basis_shell_types": shell_types,
        "basis_function_counts": _basis_function_counts(shell_types),
        "basis_details_pending": basis_details_pending,
        "preview_note": "FCHKの基底関数・MO係数が揃っている場合は厳密なGTOグリッド評価で描画します。不足時は軽量プレビューへfallbackします。",
        "charge_population_kind": charge_kind,
        "charge_population_label": charge_label,
        "atomic_charges": atom_charges,
        "charge_populations": charge_populations,
        "charge_populations_pending": charge_populations_pending,
        "charge_populations_resolved": not charge_populations_pending,
        "charge_population_summary": _text_from_charges(atom_charges, charge_label),
        "dipole_moment_debye": dipole_moment,
        "dipole_moment_summary": _text_from_dipole(dipole_moment),
    }
    if isinstance(fields, FchkLazyFields):
        fields.bind_stage_metadata(fchk_metadata)
    else:
        fchk_metadata.update({
            "fchk_geometry_ready": True,
            "fchk_full_index_pending": False,
            "fchk_full_index_ready": True,
            "fchk_full_index_build_count": 0,
            "source_fingerprint": {
                "size": int(Path(path).stat().st_size),
                "mtime_ns": int(Path(path).stat().st_mtime_ns),
            },
        })
    mol.metadata["fchk"] = fchk_metadata
    mol.metadata["dipole_moment_debye"] = dipole_moment
    mol.metadata["dipole_moment_summary"] = _text_from_dipole(dipole_moment)
    mol.metadata["mulliken_charges"] = atom_charges
    mol.metadata["charge_populations"] = charge_populations
    mol.metadata["charge_population_kind"] = charge_kind
    mol.metadata["charge_population_label"] = charge_label
    mol.metadata["charge_population_summary"] = _text_from_charges(atom_charges, charge_label)
    mol.metadata["orbital_analysis"] = {
        "source": "fchk",
        "source_label": "Gaussian fchk",
        "orbitals": orbitals,
        "n_basis": fchk_metadata["n_basis"],
        "n_independent_functions": fchk_metadata["n_independent_functions"],
        "n_alpha_electrons": fchk_metadata["n_alpha_electrons"],
        "n_beta_electrons": fchk_metadata["n_beta_electrons"],
        "charge": fchk_metadata["charge"],
        "multiplicity": fchk_metadata["multiplicity"],
        "total_energy_hartree": fchk_metadata["total_energy_hartree"],
        "has_orbital_coefficients": True,
        "preview_note": fchk_metadata["preview_note"],
    }
    mol.metadata.update({"tree_kind": "fchk", "file_path": path})
    startup_duration(
        "fchk.metadata",
        metadata_started,
        path=str(path),
        atom_count=n_atoms,
        orbital_count=len(orbitals),
        deferred_field_count=len(lazy_deferred_labels),
    )
    report_parser_progress(opts, "fchk_read_done", current=4, total=4, path=str(path), parser="fchk", atom_count=n_atoms)
    return annotate_document_kind(mol, DocumentKind.CALCULATION)


def _validate_preview_source(mol: Molecule) -> None:
    if mol is None:
        return
    fchk = getattr(mol, "metadata", {}).get("fchk") or {}
    fields = fchk.get("fields") or {}
    if isinstance(fields, FchkLazyFields):
        fields.validate_source()


def make_fchk_orbital_preview_cube(
    mol: Molecule,
    orbital: Dict[str, Any],
    *,
    grid_spacing: float = 0.35,
    padding: float = 3.0,
    max_axis_points: int = 72,
    atom_limit: int = 350,
    interpolation_factor: int = 1,
    interpolation_enabled: Optional[bool] = None,
    interpolation_method: str = "linear",
    interpolation_grid_spacing: Optional[float] = None,
    interpolation_max_axis_points: Optional[int] = None,
) -> Any:
    """Build an FCHK orbital cube through the lazily imported rendering layer."""

    _validate_preview_source(mol)
    from molecule_editor.core.fchk_visualization import make_fchk_orbital_preview_cube as _impl

    return _impl(
        mol,
        orbital,
        grid_spacing=grid_spacing,
        padding=padding,
        max_axis_points=max_axis_points,
        atom_limit=atom_limit,
        interpolation_factor=interpolation_factor,
        interpolation_enabled=interpolation_enabled,
        interpolation_method=interpolation_method,
        interpolation_grid_spacing=interpolation_grid_spacing,
        interpolation_max_axis_points=interpolation_max_axis_points,
    )


def make_molecule_density_preview_cube(
    mol: Molecule,
    density_kind: str = "electron_density",
    *,
    grid_spacing: float = 0.35,
    padding: float = 3.0,
    max_axis_points: int = 72,
    atom_limit: int = 350,
    interpolation_factor: int = 1,
    interpolation_enabled: Optional[bool] = None,
    interpolation_method: str = "linear",
    interpolation_grid_spacing: Optional[float] = None,
    interpolation_max_axis_points: Optional[int] = None,
) -> Any:
    """Build an FCHK density cube through the lazily imported rendering layer."""

    _validate_preview_source(mol)
    from molecule_editor.core.fchk_visualization import make_molecule_density_preview_cube as _impl

    return _impl(
        mol,
        density_kind,
        grid_spacing=grid_spacing,
        padding=padding,
        max_axis_points=max_axis_points,
        atom_limit=atom_limit,
        interpolation_factor=interpolation_factor,
        interpolation_enabled=interpolation_enabled,
        interpolation_method=interpolation_method,
        interpolation_grid_spacing=interpolation_grid_spacing,
        interpolation_max_axis_points=interpolation_max_axis_points,
    )
