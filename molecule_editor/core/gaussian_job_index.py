from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any

_SCF_RE = re.compile(
    r"SCF Done:\s+E\((?P<method>[^)]+)\)\s*=\s*"
    r"(?P<energy>[-+]?\d+(?:\.\d*)?(?:[DEde][-+]?\d+)?)\s+"
    r"A\.U\.\s+after\s+(?P<cycles>\d+)\s+cycles?"
)
_SCAN_ROW_RE = re.compile(r"^\s*[BADL]\s+\d+(?:\s+\d+){1,3}\s+S\s+\d+")
_ROUTE_CONTROL_TOKENS = {"#", "#p", "#n", "#t"}


def _safe_float_token(token: str) -> float | None:
    try:
        return float(str(token).replace("D", "E").replace("d", "e"))
    except (TypeError, ValueError):
        return None


def _normalize_gaussian_route_text(route_text: str) -> str:
    """Normalize Gaussian route wrapping without changing keyword structure.

    Gaussian prints long route sections at a fixed width and may split a single
    keyword across physical lines, for example ``fr\n eq=noraman`` or
    ``geom=\n allcheck``.  Continuation lines are indented, so remove that
    newline-plus-indent boundary before tokenizing.  Remaining newlines are
    treated as ordinary whitespace.
    """

    text = str(route_text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n[ \t]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _tokenize_gaussian_route(route_text: str) -> tuple[str, ...]:
    """Return top-level Gaussian route tokens.

    Whitespace separates route keywords only at parenthesis depth zero.  This
    keeps constructs such as ``Opt=(TS, CalcFC)`` and ``SCRF=(SMD, Solvent=THF)``
    intact so values inside another keyword cannot be mistaken for independent
    job-type keywords.
    """

    route = _normalize_gaussian_route_text(route_text)
    if not route:
        return ()

    tokens: list[str] = []
    current: list[str] = []
    depth = 0
    for char in route:
        if char.isspace() and depth == 0:
            if current:
                tokens.append("".join(current))
                current = []
            continue
        current.append(char)
        if char == "(":
            depth += 1
        elif char == ")" and depth > 0:
            depth -= 1
    if current:
        tokens.append("".join(current))
    return tuple(tokens)


def _gaussian_route_keyword_name(token: str) -> str:
    """Return the top-level keyword name for one route token."""

    value = str(token or "").strip().lower()
    if not value or value in _ROUTE_CONTROL_TOKENS:
        return ""
    if value.startswith("#"):
        # Be tolerant of compact route prefixes such as ``#POpt`` while keeping
        # the common ``#P Opt`` form straightforward.
        value = value[1:]
        if value[:1] in {"p", "n", "t"}:
            value = value[1:]
    if not value:
        return ""
    separator_positions = [position for marker in ("=", "(") if (position := value.find(marker)) >= 0]
    if separator_positions:
        value = value[: min(separator_positions)]
    return value.strip()


def _gaussian_route_keyword_names(route_text: str) -> tuple[str, ...]:
    """Return normalized top-level route keyword names in source order."""

    names: list[str] = []
    for token in _tokenize_gaussian_route(route_text):
        name = _gaussian_route_keyword_name(token)
        if name:
            names.append(name)
    return tuple(names)


def _gaussian_route_keyword_token(route_text: str, keyword: str) -> str:
    """Return the first top-level route token matching *keyword*."""

    target = str(keyword or "").strip().lower()
    if not target:
        return ""
    for token in _tokenize_gaussian_route(route_text):
        if _gaussian_route_keyword_name(token) == target:
            return token
    return ""


def _gaussian_stability_mode(route_text: str) -> str:
    """Return ``check`` or ``optimize`` for a top-level Gaussian Stable keyword.

    ``Stable=Opt`` optimizes the SCF wavefunction, not the molecular geometry.
    Keep that distinction explicit so job classification and UI metadata do not
    overload the geometry-optimization meaning of ``Opt``.
    """

    token = _gaussian_route_keyword_token(route_text, "stable")
    if not token:
        return ""
    compact = re.sub(r"\s+", "", token).lower()
    option_text = compact.split("=", 1)[1] if "=" in compact else ""
    if option_text.startswith("(") and option_text.endswith(")"):
        option_text = option_text[1:-1]
    options = {part.strip() for part in option_text.split(",") if part.strip()}
    return "optimize" if "opt" in options else "check"


_CALCULATION_TYPE_LABELS = {
    "energy": "Energy",
    "optimization": "Optimization",
    "frequency": "Frequency",
    "irc": "IRC",
    "scan": "Scan",
    "td_dft": "TD-DFT",
    "td_dft_optimization": "TD-DFT Optimization",
    "wavefunction_stability": "Wavefunction Stability",
}


@dataclass(frozen=True)
class GaussianJobClassification:
    """Machine-readable classification details for one Gaussian job.

    ``job_type`` preserves Molevia's existing user-facing classification while
    the remaining fields make the reason for that classification inspectable.
    This is especially useful for distinguishing an explicit route request from
    compatibility heuristics inferred from Gaussian output text.
    """

    job_type: str
    calculation_type: str
    calculation_type_label: str
    calculation_type_source: str
    route_keywords: tuple[str, ...]
    requested_analyses: tuple[str, ...]


def _requested_analyses_from_route(route_keywords: Sequence[str]) -> tuple[str, ...]:
    mapping = {
        "opt": "optimization",
        "freq": "frequency",
        "irc": "irc",
        "scan": "scan",
        "td": "td_dft",
        "tda": "td_dft",
        "stable": "wavefunction_stability",
    }
    requested: list[str] = []
    for keyword in route_keywords:
        analysis = mapping.get(str(keyword).lower())
        if analysis and analysis not in requested:
            requested.append(analysis)
    return tuple(requested)


def _requested_analyses_from_flags(flags: Mapping[str, bool]) -> tuple[str, ...]:
    requested: list[str] = []
    for flag, analysis in (
        ("opt", "optimization"),
        ("freq", "frequency"),
        ("irc", "irc"),
        ("scan", "scan"),
        ("td", "td_dft"),
    ):
        if bool(flags.get(flag)) and analysis not in requested:
            requested.append(analysis)
    return tuple(requested)


class GaussianSharedMetadata(Mapping[str, Any]):
    """Small immutable mapping shared by all frames in one Gaussian job."""

    __slots__ = ("_data",)

    def __init__(self, values: Mapping[str, Any]) -> None:
        self._data = dict(values)

    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def __repr__(self) -> str:
        return f"GaussianSharedMetadata({self._data!r})"

    def __deepcopy__(self, memo: dict[int, Any]) -> "GaussianSharedMetadata":
        memo[id(self)] = self
        return self


class GaussianEnergyHistoryView(Sequence[float]):
    """Immutable prefix view over a job-wide SCF energy tuple.

    Gaussian optimization/IRC frames historically stored a fresh list containing
    all SCF energies observed before each orientation.  This view preserves that
    sequence contract without the quadratic list copying cost.
    """

    __slots__ = ("_values", "_stop")

    def __init__(self, values: tuple[float, ...], stop: int) -> None:
        self._values = values
        self._stop = max(0, min(int(stop), len(values)))

    def __len__(self) -> int:
        return self._stop

    def __iter__(self) -> Iterator[float]:
        for index in range(self._stop):
            yield self._values[index]

    def __getitem__(self, index: int | slice) -> float | tuple[float, ...]:
        if isinstance(index, slice):
            start, stop, step = index.indices(self._stop)
            return tuple(self._values[start:stop:step])
        normalized = index if index >= 0 else self._stop + index
        if normalized < 0 or normalized >= self._stop:
            raise IndexError(index)
        return self._values[normalized]

    def __repr__(self) -> str:
        return repr(list(self))

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Sequence):
            return list(self) == list(other)
        return False

    def to_list(self) -> list[float]:
        return list(self)


@dataclass(frozen=True)
class GaussianScfRecord:
    line_index: int
    line: str
    energy: float


@dataclass(frozen=True)
class GaussianMullikenTable:
    line_index: int
    charges: tuple[float, ...]


@dataclass(frozen=True)
class GaussianNaturalPopulationRecord:
    symbol: str
    atom_number: int
    charge: float
    core: float
    valence: float
    rydberg: float
    total: float


@dataclass(frozen=True)
class GaussianNaturalPopulationTable:
    line_index: int
    records: tuple[GaussianNaturalPopulationRecord, ...]


@dataclass(frozen=True)
class GaussianJobIndex:
    start: int
    end: int
    orientation_positions: tuple[int, ...]
    next_orientation_positions: tuple[int, ...]
    scf_records: tuple[GaussianScfRecord, ...]
    scf_positions: tuple[int, ...]
    scf_energies: tuple[float, ...]
    force_header_positions: tuple[int, ...]
    mulliken_tables: tuple[GaussianMullikenTable, ...]
    natural_population_tables: tuple[GaussianNaturalPopulationTable, ...]
    threshold_snapshots: tuple[tuple[dict[str, Any], ...], ...]
    frequency_positions: tuple[int, ...]
    td_positions: tuple[int, ...]
    dipole_positions: tuple[int, ...]
    nmr_positions: tuple[int, ...]
    has_orbital_analysis: bool
    termination_status: str
    termination_line_index: int | None
    termination_message: str
    job_type: str
    calculation_type: str
    calculation_type_label: str
    calculation_type_source: str
    route_keywords: tuple[str, ...]
    requested_analyses: tuple[str, ...]
    stability_mode: str

    def energy_history_before(self, line_index: int) -> GaussianEnergyHistoryView:
        positions = self.scf_positions
        return GaussianEnergyHistoryView(self.scf_energies, bisect_left(positions, int(line_index)))

    def energy_for_orientation(self, orient_pos: int, next_orient: int) -> float | None:
        positions = self.scf_positions
        index = bisect_left(positions, int(orient_pos))
        if index < len(self.scf_records) and self.scf_records[index].line_index < int(next_orient):
            return self.scf_records[index].energy
        if index > 0:
            return self.scf_records[index - 1].energy
        return None

    def scf_line_for_orientation(self, orient_pos: int, next_orient: int) -> tuple[int, str] | None:
        positions = self.scf_positions
        index = bisect_left(positions, int(orient_pos))
        if index < len(self.scf_records) and self.scf_records[index].line_index < int(next_orient):
            record = self.scf_records[index]
            return record.line_index, record.line
        if index > 0:
            record = self.scf_records[index - 1]
            return record.line_index, record.line
        return None

    def thresholds_for_orientation(self, ordinal: int) -> list[dict[str, Any]]:
        if 0 <= int(ordinal) < len(self.threshold_snapshots):
            return [dict(row) for row in self.threshold_snapshots[int(ordinal)]]
        return []

    def mulliken_charges_for(self, atom_count: int) -> list[float]:
        count = int(atom_count)
        for table in reversed(self.mulliken_tables):
            if count <= 0 or len(table.charges) == count:
                return list(table.charges[:count] if count > 0 else table.charges)
        return []

    def natural_population_for(self, atom_count: int) -> list[GaussianNaturalPopulationRecord]:
        count = int(atom_count)
        for table in reversed(self.natural_population_tables):
            if count <= 0 or len(table.records) == count:
                records = table.records[:count] if count > 0 else table.records
                return list(records)
        return []

    def npa_charges_for(self, atom_count: int) -> list[float]:
        return [row.charge for row in self.natural_population_for(atom_count)]

    def forces_for_orientation(
        self,
        lines: Sequence[str],
        orient_pos: int,
        next_orient: int,
        atom_count: int,
    ) -> list[tuple[float, float, float]]:
        if not self.force_header_positions or atom_count <= 0:
            return []
        lower = max(self.start, int(orient_pos) - 700)
        upper = min(self.end, max(int(next_orient), int(orient_pos) + 1) + 700)
        lo = bisect_left(self.force_header_positions, lower)
        hi = bisect_left(self.force_header_positions, upper)
        candidates = self.force_header_positions[lo:hi]
        if not candidates:
            return []
        step_lo = bisect_left(candidates, int(orient_pos))
        step_hi = bisect_left(candidates, int(next_orient))
        in_step = candidates[step_lo:step_hi]
        selected = min(in_step or candidates, key=lambda pos: abs(pos - int(orient_pos)))
        return _parse_force_table_at(lines, selected, self.end, int(atom_count))


def _parse_scf_record(line_index: int, line: str) -> GaussianScfRecord | None:
    match = _SCF_RE.search(line)
    if not match:
        return None
    energy = _safe_float_token(match.group("energy"))
    if energy is None:
        return None
    return GaussianScfRecord(int(line_index), line.rstrip(), float(energy))


def _parse_threshold_row(line: str, row_names: Sequence[str]) -> dict[str, Any] | None:
    if not any(name in line for name in row_names):
        return None
    parts = line.split()
    if len(parts) < 5:
        return None
    try:
        return {
            "name": " ".join(parts[:-3]),
            "value": float(parts[-3]),
            "threshold": float(parts[-2]),
            "ok": parts[-1].upper().startswith("Y"),
        }
    except ValueError:
        return None


def _parse_mulliken_table(lines: Sequence[str], header_index: int, end: int) -> GaussianMullikenTable | None:
    table: list[float] = []
    j = int(header_index) + 1
    while j < int(end):
        raw = lines[j].strip()
        if not raw:
            if table:
                break
            j += 1
            continue
        if raw.startswith("Sum of") or raw.startswith("Total atomic charges"):
            break
        parts = raw.split()
        if len(parts) >= 3 and parts[0].isdigit():
            charge = _safe_float_token(parts[2])
            if charge is not None:
                table.append(float(charge))
                j += 1
                continue
        if table and ("charges" in raw.lower() or "Dipole" in raw or "Population" in raw):
            break
        j += 1
    if not table:
        return None
    return GaussianMullikenTable(int(header_index), tuple(table))


def _parse_natural_population_table(
    lines: Sequence[str],
    header_index: int,
    end: int,
) -> GaussianNaturalPopulationTable | None:
    records: list[GaussianNaturalPopulationRecord] = []
    j = int(header_index) + 1
    while j < int(end):
        raw = lines[j].strip()
        parts = raw.split()
        if len(parts) >= 7 and parts[1].isdigit():
            values = [_safe_float_token(token) for token in parts[2:7]]
            if all(value is not None for value in values):
                records.append(
                    GaussianNaturalPopulationRecord(
                        symbol=str(parts[0]),
                        atom_number=int(parts[1]),
                        charge=float(values[0]),
                        core=float(values[1]),
                        valence=float(values[2]),
                        rydberg=float(values[3]),
                        total=float(values[4]),
                    )
                )
                j += 1
                continue
        if records and (raw.startswith("=") or raw.startswith("* Total") or "Natural Population Analysis" in raw):
            break
        j += 1
    if not records:
        return None
    return GaussianNaturalPopulationTable(int(header_index), tuple(records))


def _parse_force_table_at(
    lines: Sequence[str],
    header_index: int,
    end: int,
    atom_count: int,
) -> list[tuple[float, float, float]]:
    forces: list[tuple[float, float, float]] = []
    j = int(header_index) + 1
    while j < int(end):
        line = lines[j]
        parts = line.split()
        if len(parts) >= 5 and parts[0].lstrip("-").isdigit() and parts[1].lstrip("-").isdigit():
            values = tuple(_safe_float_token(token) for token in parts[-3:])
            if all(value is not None for value in values):
                forces.append((float(values[0]), float(values[1]), float(values[2])))  # type: ignore[arg-type]
                if len(forces) >= atom_count:
                    return forces
        elif forces and ("----------------" in line or not line.strip()):
            return forces
        j += 1
    return forces


def _classify_job_details(route_text: str, flags: Mapping[str, bool]) -> GaussianJobClassification:
    """Classify a Gaussian job and record why that classification was chosen.

    When Gaussian prints a usable route section, that route describes the
    calculation the user requested and therefore takes precedence over
    incidental output markers.  In particular, frequency jobs may run internal
    Berny machinery and print ``Optimization completed`` / ``Stationary point
    found`` without being geometry optimizations.

    Output-derived flags remain a compatibility fallback for truncated, legacy,
    or otherwise incomplete outputs where no usable route section was captured.
    """

    route_keywords = _gaussian_route_keyword_names(route_text)
    route_keyword_set = set(route_keywords)
    if route_keywords:
        source = "route"
        requested_analyses = _requested_analyses_from_route(route_keywords)
        has_td = bool(route_keyword_set.intersection({"td", "tda"}))
        has_opt = "opt" in route_keyword_set
        has_irc = "irc" in route_keyword_set
        has_freq = "freq" in route_keyword_set
        has_scan = "scan" in route_keyword_set
    else:
        source = "output_heuristic"
        requested_analyses = _requested_analyses_from_flags(flags)
        has_td = bool(flags.get("td"))
        has_opt = bool(flags.get("opt"))
        has_irc = bool(flags.get("irc"))
        has_freq = bool(flags.get("freq"))
        has_scan = bool(flags.get("scan"))

    if has_irc:
        job_type, calculation_type = "IRC", "irc"
    elif has_scan and has_opt:
        job_type, calculation_type = "Scan", "scan"
    elif has_td and has_opt:
        job_type, calculation_type = "TD-DFT構造最適化", "td_dft_optimization"
    elif has_opt:
        job_type, calculation_type = "構造最適化", "optimization"
    elif has_freq:
        job_type, calculation_type = "振動数計算", "frequency"
    elif has_td:
        job_type, calculation_type = "TD-DFT", "td_dft"
    elif "stable" in route_keyword_set:
        job_type, calculation_type = "波動関数安定性計算", "wavefunction_stability"
    else:
        job_type, calculation_type = "エネルギー計算", "energy"

    return GaussianJobClassification(
        job_type=job_type,
        calculation_type=calculation_type,
        calculation_type_label=_CALCULATION_TYPE_LABELS[calculation_type],
        calculation_type_source=source,
        route_keywords=tuple(route_keywords),
        requested_analyses=requested_analyses,
    )


def _classify_job(route_text: str, flags: dict[str, bool]) -> str:
    """Compatibility wrapper returning Molevia's existing job-type label."""

    return _classify_job_details(route_text, flags).job_type


def build_gaussian_job_index(
    lines: Sequence[str],
    start: int,
    end: int,
    *,
    route_text: str,
    optimization_row_names: Sequence[str],
    completed_by_following_job: bool = False,
) -> GaussianJobIndex:
    """Build all structure-adjacent Gaussian indexes in one forward pass."""

    orientations: list[int] = []
    scf_records: list[GaussianScfRecord] = []
    force_headers: list[int] = []
    mulliken_tables: list[GaussianMullikenTable] = []
    natural_population_tables: list[GaussianNaturalPopulationTable] = []
    threshold_snapshots: list[tuple[dict[str, Any], ...]] = []
    current_thresholds: list[dict[str, Any]] = []
    frequency_positions: list[int] = []
    td_positions: list[int] = []
    dipole_positions: list[int] = []
    nmr_positions: list[int] = []
    has_orbitals = False
    termination_status = "incomplete"
    termination_line_index: int | None = None
    termination_message = ""
    flags = {"td": False, "opt": False, "irc": False, "freq": False, "scan": False}

    for line_index in range(int(start), int(end)):
        line = lines[line_index]
        lower = line.lower()
        if "Standard orientation:" in line or "Input orientation:" in line or "Z-Matrix orientation:" in line:
            orientations.append(line_index)
            threshold_snapshots.append(tuple(dict(row) for row in current_thresholds[-4:]))
        if "SCF Done:" in line:
            record = _parse_scf_record(line_index, line)
            if record is not None:
                scf_records.append(record)
        if "Cartesian Forces:" in line or "Forces (Hartrees/Bohr)" in line:
            force_headers.append(line_index)
        if "Mulliken" in line and "charge" in lower:
            table = _parse_mulliken_table(lines, line_index, end)
            if table is not None:
                mulliken_tables.append(table)
        if "Summary of Natural Population Analysis" in line:
            table = _parse_natural_population_table(lines, line_index, end)
            if table is not None:
                natural_population_tables.append(table)
        threshold = _parse_threshold_row(line, optimization_row_names)
        if threshold is not None:
            current_thresholds.append(threshold)
        if "Frequencies --" in line:
            frequency_positions.append(line_index)
            flags["freq"] = True
        if "Excitation energies and oscillator strengths" in line:
            td_positions.append(line_index)
            flags["td"] = True
        if "Dipole moment" in line and "Debye" in line:
            dipole_positions.append(line_index)
        if "Isotropic" in line and "Anisotropy" in line:
            nmr_positions.append(line_index)
        if "occ. eigenvalues --" in line or "virt. eigenvalues --" in line:
            has_orbitals = True
        if "Error termination" in line or "Erroneous write" in line:
            # Error termination takes precedence over any other marker found in
            # the same job range.  This is intentionally captured in the
            # existing single-pass job index so termination classification does
            # not add another whole-job scan to initial loading.
            termination_status = "error"
            termination_line_index = line_index
            termination_message = line.rstrip()
        elif "Normal termination of Gaussian" in line and termination_status != "error":
            termination_status = "normal"
            termination_line_index = line_index
            termination_message = line.rstrip()
        if "Optimization completed" in line or "Stationary point found" in line:
            flags["opt"] = True
        if "NET REACTION COORDINATE" in line:
            flags["irc"] = True
        if "scan point" in lower or _SCAN_ROW_RE.search(line):
            flags["scan"] = True

    # A Link1/internal-job boundary is itself evidence that the preceding
    # Gaussian step completed sufficiently to hand control to the next job.
    # Gaussian does not always print a standalone Normal termination marker for
    # every internal Link1 step, so only the final unterminated range is
    # classified as incomplete.
    if termination_status == "incomplete" and completed_by_following_job:
        termination_status = "normal"

    classification = _classify_job_details(route_text, flags)
    next_orientations = tuple(orientations[1:] + [int(end)])
    return GaussianJobIndex(
        start=int(start),
        end=int(end),
        orientation_positions=tuple(orientations),
        next_orientation_positions=next_orientations,
        scf_records=tuple(scf_records),
        scf_positions=tuple(record.line_index for record in scf_records),
        scf_energies=tuple(record.energy for record in scf_records),
        force_header_positions=tuple(force_headers),
        mulliken_tables=tuple(mulliken_tables),
        natural_population_tables=tuple(natural_population_tables),
        threshold_snapshots=tuple(threshold_snapshots),
        frequency_positions=tuple(frequency_positions),
        td_positions=tuple(td_positions),
        dipole_positions=tuple(dipole_positions),
        nmr_positions=tuple(nmr_positions),
        has_orbital_analysis=bool(has_orbitals),
        termination_status=termination_status,
        termination_line_index=termination_line_index,
        termination_message=termination_message,
        job_type=classification.job_type,
        calculation_type=classification.calculation_type,
        calculation_type_label=classification.calculation_type_label,
        calculation_type_source=classification.calculation_type_source,
        route_keywords=classification.route_keywords,
        requested_analyses=classification.requested_analyses,
        stability_mode=_gaussian_stability_mode(route_text),
    )
