from __future__ import annotations
import re
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from molecule_editor.config.constants import MAX_ATOMS
from molecule_editor.core.bonds import infer_bonds
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.frame_topology import SharedFrameTopology, atom_records, lazy_frame_from_atoms
from molecule_editor.core.performance import perf_event, perf_span
from molecule_editor.core.startup_trace import startup_duration, startup_span, startup_timer
from molecule_editor.core.document_options import DocumentLoadOptions, coerce_load_options
from molecule_editor.core.parser_progress import check_parser_cancelled, report_parser_progress
from molecule_editor.core.gaussian_lazy import GaussianLazyDict, GaussianLazyList, GaussianLazyText
from molecule_editor.core.gaussian_frequency_preview import parse_frequency_preview
from molecule_editor.core.gaussian_titles import gaussian_structure_short_title
from molecule_editor.core.gaussian_job_index import GaussianSharedMetadata, build_gaussian_job_index
from molecule_editor.core.gaussian_result_formatting import (
    aggregate_termination_status as _aggregate_termination_status, gaussian_messages_text as _gaussian_messages_text,
    orbital_rank_label as _rank_label, td_states_text as _td_states_text, termination_status_label as _termination_status_label,
)
from molecule_editor.core.bond_order_inference import apply_auto_bond_order_inference, mark_inferred_bond_connectivity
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
_CHARGE_MULT_RE = re.compile(r"^\s*Charge\s*=\s*([+-]?\d+)\s+Multiplicity\s*=\s*(\d+)\s*$")
_SCF_RE = re.compile(
    r"SCF Done:\s+E\((?P<method>[^)]+)\)\s*=\s*"
    r"(?P<energy>[-+]?\d+(?:\.\d*)?(?:[DEde][-+]?\d+)?)\s+"
    r"A\.U\.\s+after\s+(?P<cycles>\d+)\s+cycles?"
)
_HARTREE_TO_EV = 27.211386245988
_ORBITAL_EIGEN_RE = re.compile(
    r"^\s*(?:(?P<spin>Alpha|Beta)\s+)?(?P<kind>occ\.|virt\.)\s+eigenvalues\s+--\s+(?P<values>.+?)\s*$",
    re.IGNORECASE,
)
_ELECTRON_COUNT_RE = re.compile(r"(?P<alpha>\d+)\s+alpha\s+electrons\s+(?P<beta>\d+)\s+beta\s+electrons", re.IGNORECASE)
_BASIS_COUNT_RE = re.compile(r"(?P<basis>\d+)\s+basis functions", re.IGNORECASE)
_GAUSSIAN_ORBITAL_ANALYSIS_BASE_CACHE: Dict[Tuple[str, int, int, str], Dict[str, Any]] = {}
def _clear_gaussian_log_lazy_base_caches_for_tests() -> None:
    _GAUSSIAN_ORBITAL_ANALYSIS_BASE_CACHE.clear()
def _resolve_lazy_gaussian_list(path: str, start: int, end: int, section: str, job_type: str = "") -> List[Any]:
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    safe_start = max(0, min(int(start), len(lines)))
    safe_end = max(safe_start, min(int(end), len(lines)))
    if section == "frequencies":
        return list(_parse_frequencies(lines, safe_start, safe_end))
    if section == "td_states":
        return list(_parse_td_states(lines, safe_start, safe_end))
    if section == "scf_history":
        return list(_parse_scf_history(lines, safe_start, safe_end))
    if section == "gaussian_messages":
        return list(_parse_gaussian_messages(lines, safe_start, safe_end))
    if section == "nmr_shieldings":
        return list(_parse_nmr_shieldings(lines, safe_start, safe_end))
    return []
def _resolve_lazy_gaussian_dict(path: str, start: int, end: int, section: str, job_type: str = "", extra: Optional[dict] = None) -> Dict[str, Any]:
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    safe_start = max(0, min(int(start), len(lines)))
    safe_end = max(safe_start, min(int(end), len(lines)))
    payload: Dict[str, Any] = {}
    if section == "orbital_analysis":
        cache_key = (str(path), int(safe_start), int(safe_end), str(job_type or ""))
        base_payload = _GAUSSIAN_ORBITAL_ANALYSIS_BASE_CACHE.get(cache_key)
        if base_payload is None:
            base_payload = dict(_orbital_analysis_from_log(lines, safe_start, safe_end))
            _GAUSSIAN_ORBITAL_ANALYSIS_BASE_CACHE[cache_key] = dict(base_payload)
        payload.update(base_payload)
    payload.update(dict(extra or {}))
    return payload
def _lazy_gaussian_list(path: str, start: int, end: int, section: str, *, job_type: str = "") -> GaussianLazyList:
    return GaussianLazyList(path, start, end, section, job_type=job_type, resolver=_resolve_lazy_gaussian_list)
def _lazy_gaussian_dict(path: str, start: int, end: int, section: str, *, job_type: str = "", extra: Optional[dict] = None) -> GaussianLazyDict:
    return GaussianLazyDict(path, start, end, section, job_type=job_type, extra=extra, resolver=_resolve_lazy_gaussian_dict)
def _resolve_lazy_gaussian_text(path: str, start: int, end: int, section: str, job_type: str = "") -> str:
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    safe_start = max(0, min(int(start), len(lines)))
    safe_end = max(safe_start, min(int(end), len(lines)))
    if section == "scf_history":
        return _scf_history_text(_parse_scf_history(lines, safe_start, safe_end))
    if section == "optimization_history":
        return _optimization_history_text(_parse_optimization_history(lines, safe_start, safe_end))
    if section == "gaussian_messages":
        return _gaussian_messages_text(_parse_gaussian_messages(lines, safe_start, safe_end))
    if section == "td_states":
        return _td_states_text(_parse_td_states(lines, safe_start, safe_end))
    if section == "dipole_moment":
        moments = _parse_dipole_moments(lines, safe_start, safe_end)
        return _dipole_moment_text(moments[-1] if moments else None)
    if section == "nmr_shieldings":
        return _nmr_shieldings_text(_parse_nmr_shieldings(lines, safe_start, safe_end))
    return ""
def _lazy_gaussian_text(path: str, start: int, end: int, section: str, *, job_type: str = "") -> GaussianLazyText:
    return GaussianLazyText(path, start, end, section, job_type=job_type, resolver=_resolve_lazy_gaussian_text)
def _route_requests_frequency(route_text: str, job_type: str) -> bool:
    upper = str(route_text or "").upper()
    return "FREQ" in upper or str(job_type or "") == "振動数計算"
def _route_requests_td(route_text: str, job_type: str) -> bool:
    upper = str(route_text or "").upper()
    return "TD" in upper or "TD" in str(job_type or "").upper()
def _parse_numeric_values(text: str) -> List[float]:
    values: List[float] = []
    for token in text.split():
        try:
            values.append(float(token.replace("D", "E").replace("d", "e")))
        except ValueError:
            continue
    return values
def _extract_electron_counts(lines: Sequence[str], start: int, end: int) -> Tuple[int, int]:
    for i in range(start, end):
        m = _ELECTRON_COUNT_RE.search(lines[i])
        if m:
            return int(m.group("alpha")), int(m.group("beta"))
    return 0, 0
def _extract_basis_count(lines: Sequence[str], start: int, end: int) -> int:
    for i in range(start, end):
        m = _BASIS_COUNT_RE.search(lines[i])
        if m:
            try:
                return int(m.group("basis"))
            except Exception:
                return 0
    return 0
def _has_orbital_eigenvalue_lines(lines: Sequence[str], start: int, end: int) -> bool:
    for i in range(start, end):
        if _ORBITAL_EIGEN_RE.match(lines[i]):
            return True
    return False
def _last_orbital_eigenvalue_block(lines: Sequence[str], start: int, end: int) -> List[Tuple[str, str, List[float]]]:
    """Return the last contiguous Gaussian orbital eigenvalue block.

    Geometry optimizations may print one block per step.  Using the last block
    keeps the analysis aligned with the final displayed structure, while still
    supporting single-point logs.
    """
    blocks: List[List[Tuple[str, str, List[float]]]] = []
    current: List[Tuple[str, str, List[float]]] = []
    last_match = -10_000
    for i in range(start, end):
        m = _ORBITAL_EIGEN_RE.match(lines[i])
        if not m:
            if current and i - last_match > 2:
                blocks.append(current)
                current = []
            continue
        if current and i - last_match > 2:
            blocks.append(current)
            current = []
        spin = (m.group("spin") or "Restricted").capitalize()
        kind = "occ" if m.group("kind").lower().startswith("occ") else "virt"
        values = _parse_numeric_values(m.group("values") or "")
        if values:
            current.append((spin, kind, values))
            last_match = i
    if current:
        blocks.append(current)
    return blocks[-1] if blocks else []
def _make_log_orbital_records(lines: Sequence[str], start: int, end: int) -> List[Dict[str, Any]]:
    block = _last_orbital_eigenvalue_block(lines, start, end)
    if not block:
        return []

    buckets: Dict[str, Dict[str, List[float]]] = {
        "Alpha": {"occ": [], "virt": []},
        "Beta": {"occ": [], "virt": []},
        "Restricted": {"occ": [], "virt": []},
    }
    for spin, kind, values in block:
        key = spin if spin in buckets else "Restricted"
        buckets[key][kind].extend(values)

    records: List[Dict[str, Any]] = []
    if buckets["Restricted"]["occ"] or buckets["Restricted"]["virt"]:
        energies = buckets["Restricted"]["occ"] + buckets["Restricted"]["virt"]
        homo = len(buckets["Restricted"]["occ"])
        for i, energy in enumerate(energies, start=1):
            records.append({
                "spin": "Restricted",
                "spin_label": "制限",
                "index": i,
                "rank": _rank_label(i, homo),
                "occupation": 2.0 if i <= homo else 0.0,
                "energy_hartree": float(energy),
                "energy_ev": float(energy) * _HARTREE_TO_EV,
                "is_placeholder_drawable": False,
                "source": "gaussian_log",
            })
        return records

    for spin, label in (("Alpha", "α"), ("Beta", "β")):
        occ = buckets[spin]["occ"]
        virt = buckets[spin]["virt"]
        if not occ and not virt:
            continue
        energies = occ + virt
        homo = len(occ)
        for i, energy in enumerate(energies, start=1):
            records.append({
                "spin": spin,
                "spin_label": label,
                "index": i,
                "rank": _rank_label(i, homo),
                "occupation": 1.0 if i <= homo else 0.0,
                "energy_hartree": float(energy),
                "energy_ev": float(energy) * _HARTREE_TO_EV,
                "is_placeholder_drawable": False,
                "source": "gaussian_log",
            })
    return records
def _orbital_analysis_from_log(lines: Sequence[str], start: int, end: int) -> Dict[str, Any]:
    orbitals = _make_log_orbital_records(lines, start, end)
    if not orbitals:
        return {}
    n_alpha, n_beta = _extract_electron_counts(lines, start, end)
    return {
        "source": "gaussian_log",
        "source_label": "Gaussian log/out",
        "orbitals": orbitals,
        "n_alpha_electrons": n_alpha,
        "n_beta_electrons": n_beta,
        "n_basis": _extract_basis_count(lines, start, end),
        "has_orbital_coefficients": False,
        "preview_note": "このGaussian log/outには軌道係数がないため、軌道準位・占有数・エネルギーのみ表示します。描画にはFCHKまたはCubeなどの軌道データが必要です。",
    }

_OPT_ROW_NAMES = (
    "Maximum Force",
    "RMS     Force",
    "Maximum Displacement",
    "RMS     Displacement",
)

_JOB_TYPE_LABELS = {
    "エネルギー計算": "Energy",
    "構造最適化": "Optimization",
    "振動数計算": "Frequency",
    "IRC": "IRC",
    "TD-DFT": "TD-DFT",
    "TD-DFT構造最適化": "TD-DFT Optimization",
    "Scan": "Scan",
    "波動関数安定性計算": "Wavefunction Stability",
}
def _job_type_label(job_type: str) -> str:
    return _JOB_TYPE_LABELS.get(job_type, job_type)
def _symbol_from_atomic_number(n: int) -> str:
    return _ATOMIC_NUMBER_TO_SYMBOL[n] if 0 < n < len(_ATOMIC_NUMBER_TO_SYMBOL) else "X"
def _ensure_gaussian_atom_limit(n_atoms: int, path: str = "") -> None:
    if n_atoms > MAX_ATOMS:
        where = f" in {path}" if path else ""
        raise ValueError(f"このエディタは最大 {MAX_ATOMS:,} 原子までです{where}。ファイルには {n_atoms:,} 原子があります。")
def _finalize_gaussian_molecule(mol: Molecule, options: DocumentLoadOptions | None = None) -> Molecule:
    _ensure_gaussian_atom_limit(len(mol.atoms), mol.path)
    if not mol.bonds: infer_bonds(mol); mark_inferred_bond_connectivity(mol, source="distance")
    apply_auto_bond_order_inference(mol, mode=coerce_load_options(options).auto_bond_order_inference)
    return mol
def _safe_float_token(token: str) -> Optional[float]:
    try:
        return float(token.replace("D", "E").replace("d", "e"))
    except Exception:
        return None
def _is_dash_line(line: str, min_len: int = 5) -> bool:
    s = line.strip()
    return len(s) >= min_len and set(s) == {"-"}
def _line_block_text(lines: Sequence[str]) -> str:
    return "\n".join(line.rstrip() for line in lines if line.strip()).strip()
def _parse_gaussian_orientation_block(lines: Sequence[str], start_index: int) -> Tuple[List[Atom], int]:
    atoms: List[Atom] = []
    i = start_index
    dash_seen = 0
    while i < len(lines):
        if _is_dash_line(lines[i]):
            dash_seen += 1
            i += 1
            if dash_seen == 2:
                break
            continue
        i += 1
    while i < len(lines):
        line = lines[i]
        if _is_dash_line(line):
            break
        parts = line.split()
        if len(parts) >= 6:
            try:
                atomic_number = int(float(parts[1]))
                x, y, z = float(parts[3]), float(parts[4]), float(parts[5])
                atoms.append(Atom(_symbol_from_atomic_number(atomic_number), x, y, z))
            except ValueError:
                pass
        i += 1
    return atoms, i
def _is_gaussian_job_start(line: str) -> bool:
    from molecule_editor.core.gaussian_job_boundaries import is_gaussian_job_start

    return is_gaussian_job_start(line)


def _gaussian_job_ranges(lines: Sequence[str]) -> List[Tuple[int, int]]:
    from molecule_editor.core.gaussian_job_boundaries import gaussian_job_ranges

    return list(gaussian_job_ranges(lines))

def _dash_blocks(lines: Sequence[str], start: int, end: int, max_scan: int = 800) -> List[Tuple[int, int, List[str]]]:
    blocks: List[Tuple[int, int, List[str]]] = []
    i = start
    scan_end = min(end, start + max_scan)
    while i < scan_end:
        if not _is_dash_line(lines[i]):
            i += 1
            continue
        j = i + 1
        while j < scan_end and not _is_dash_line(lines[j]):
            j += 1
        if j < scan_end:
            blocks.append((i, j, list(lines[i + 1:j])))
            i = j + 1
        else:
            break
    return blocks
def _gaussian_header_offset_index(lines: Sequence[str], start: int, end: int) -> Dict[str, Any]:
    """Return lightweight header offsets for one Gaussian job.

    The initial parse path should not repeatedly scan the same header window for
    route, title and charge/multiplicity information.  This small index is built
    once per job and is intentionally limited to the early header region.
    Heavy result sections remain lazy and are not parsed here.
    """
    route_lines: List[str] = []
    route_start = -1
    route_end = start
    title = ""
    title_start = -1
    charge_mult = ""
    charge_line = -1
    route_done = False
    for i, j, block in _dash_blocks(lines, start, end, max_scan=1000):
        cleaned = [line.rstrip() for line in block if line.strip()]
        if not route_done and any(line.lstrip().startswith("#") for line in block):
            route_lines = cleaned
            route_start = i + 1
            route_end = j + 1
            route_done = True
            continue
    if route_done and not title:
        title_records: List[str] = []
        for k in range(route_end, min(end, route_end + 120)):
            line = lines[k]
            stripped = line.strip()
            if not stripped:
                continue
            if _is_dash_line(line):
                if title_records:
                    break
                continue
            if _CHARGE_MULT_RE.match(line):
                break
            if stripped.startswith("#"):
                continue
            if stripped in {"Symbolic Z-matrix:", "Input orientation:", "Standard orientation:"}:
                break
            title_records.append(line.rstrip())
            if title_start < 0:
                title_start = k
        title = _line_block_text(title_records)
    if not route_lines:
        route_lines = _gaussian_route_lines(lines, start, end)
        route_start = -1
        route_end = start
    if not title:
        title = _gaussian_route_title(lines, start, end)
    for i in range(start, end):
        m = _CHARGE_MULT_RE.match(lines[i])
        if m:
            charge_mult = f"Charge = {int(m.group(1)):2d} Multiplicity = {int(m.group(2))}"
            charge_line = i
            break
    return {
        "route_lines": route_lines,
        "route_text": _compact_route_lines(route_lines),
        "route_start": route_start,
        "route_end": route_end,
        "title": title,
        "title_start": title_start,
        "charge_multiplicity": charge_mult,
        "charge_line": charge_line,
    }

def _gaussian_route_lines(lines: Sequence[str], start: int, end: int) -> List[str]:
    # Per Gaussian output: route section is the block between two long dashed lines
    # and contains a line beginning with '#'.  Continuation lines are preserved.
    for _i, _j, block in _dash_blocks(lines, start, end, max_scan=1000):
        if any(line.lstrip().startswith("#") for line in block):
            return [line.rstrip() for line in block if line.strip()]

    # Fallback for incomplete logs where dashed delimiters were removed.
    route_lines: List[str] = []
    in_route = False
    for i in range(start, min(end, start + 500)):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("#"):
            in_route = True
            route_lines.append(line.rstrip())
            continue
        if in_route:
            if not stripped:
                break
            route_lines.append(line.rstrip())
    return route_lines

def _compact_route_lines(route_lines: Sequence[str]) -> str:
    return _line_block_text(route_lines)

def _ordered_unique_records(records: Sequence[Tuple[int, str]]) -> List[str]:
    """Return non-empty record lines in source-log order.

    The function name is kept for compatibility with existing call sites, but it
    no longer removes duplicate text globally.  Gaussian output may legitimately
    contain identical lines in different places, and removing them can change the
    meaning of a step or TD-DFT summary.
    """
    return [line for _idx, line in sorted(records, key=lambda x: x[0]) if line]

def _append_block_records(records: List[Tuple[int, str]], start_index: int, block: Sequence[str]) -> None:
    for offset, line in enumerate(block):
        records.append((start_index + offset, line.rstrip()))

def _is_basis_summary_line(line: str) -> bool:
    return any(
        key in line
        for key in (
            "Standard basis:",
            "symmetry adapted cartesian basis functions",
            "symmetry adapted basis functions",
            "basis functions,",
            "alpha electrons",
            "beta electrons",
            "nuclear repulsion energy",
            "NAtoms=",
        )
    )

def _is_termination_summary_line(line: str) -> bool:
    return any(
        key in line
        for key in (
            "Job cpu time:",
            "Elapsed time:",
            "File lengths",
            "Normal termination of Gaussian",
            "Error termination",
            "Erroneous write",
        )
    )

def _is_symmetry_summary_line(line: str) -> bool:
    return any(
        key in line
        for key in (
            "Symmetry turned off",
            "Stoichiometry",
            "Framework group",
            "Deg. of freedom",
            "Full point group",
            "Largest Abelian subgroup",
            "Largest concise Abelian subgroup",
        )
    )

def _is_convergence_summary_line(line: str) -> bool:
    return (
        ("Item" in line and "Value" in line and "Threshold" in line and "Converged" in line)
        or any(name in line for name in _OPT_ROW_NAMES)
    )

def _is_thermo_summary_line(line: str) -> bool:
    return any(
        key in line
        for key in (
            "Temperature",
            "Zero-point correction=",
            "Thermal correction to Energy=",
            "Thermal correction to Enthalpy=",
            "Thermal correction to Gibbs Free Energy=",
            "Sum of electronic and zero-point Energies=",
            "Sum of electronic and thermal Energies=",
            "Sum of electronic and thermal Enthalpies=",
            "Sum of electronic and thermal Free Energies=",
        )
    )

def _is_td_summary_line(line: str) -> bool:
    return (
        "Excitation energies and oscillator strengths" in line
        or bool(re.match(r"\s*Excited State\s+\d+:", line))
        or bool(re.match(r"\s*\d+\s*->\s*\d+", line))
        or "This state for optimization" in line
        or "Total Energy, E(TD-HF/TD-DFT)" in line
        or "Copying the excited state density" in line
        or "SavETr:" in line
    )

def _summary_group_key(line: str) -> str:
    if not line.strip():
        return "blank"
    if line.lstrip().startswith("#"):
        return "route"
    if _CHARGE_MULT_RE.match(line):
        return "charge"
    if _is_symmetry_summary_line(line):
        return "symmetry"
    if _is_basis_summary_line(line):
        return "basis"
    if "SCF Done:" in line:
        return "scf"
    if "Cartesian Forces:" in line:
        return "forces"
    if _is_convergence_summary_line(line):
        return "convergence"
    if "Predicted change in Energy" in line:
        return "predicted_change"
    if any(k in line for k in ("Optimization completed", "-- Stationary point found.", "Optimization stopped")):
        return "optimization_message"
    if "NET REACTION COORDINATE UP TO THIS POINT" in line:
        return "irc"
    if _is_thermo_summary_line(line):
        return "thermochemistry"
    if _is_td_summary_line(line):
        return "td"
    if _is_termination_summary_line(line):
        return "termination"
    return "other"

def _format_summary_lines(lines: Sequence[str], title: object | None = "") -> str:
    """Insert a blank line after each information group.

    Gaussian route sections may span multiple lines.  Continuation lines often
    start with spaces and do not begin with '#', so keep indented continuation
    lines in the route group to avoid inserting blank lines inside the route.
    """
    title_text = str(title or "").strip()
    out: List[str] = []
    prev_group = ""
    for raw in lines:
        line = raw.rstrip()
        if not line:
            continue
        group = "title" if title_text and line.strip() == title_text else _summary_group_key(line)
        if prev_group == "route" and group == "other" and raw[:1].isspace():
            group = "route"
        if out and prev_group and group != prev_group:
            if out[-1] != "":
                out.append("")
        out.append(line)
        prev_group = group
    return "\n".join(out).rstrip()

def _latest_scf_record(lines: Sequence[str], start: int, end: int) -> Optional[Tuple[int, str]]:
    latest: Optional[Tuple[int, str]] = None
    for i in range(start, end):
        if "SCF Done:" in lines[i]:
            latest = (i, lines[i].rstrip())
    return latest

def _first_scf_record(lines: Sequence[str], start: int, end: int) -> Optional[Tuple[int, str]]:
    for i in range(start, end):
        if "SCF Done:" in lines[i]:
            return i, lines[i].rstrip()
    return None

def _scf_energy_from_record(record: Optional[Tuple[int, str]]) -> Optional[float]:
    if record is None:
        return None
    return _extract_scf_energy(record[1])

def _latest_optimization_table_records(lines: Sequence[str], start: int, end: int) -> List[Tuple[int, str]]:
    header = -1
    for i in range(start, end):
        if "Item" in lines[i] and "Value" in lines[i] and "Threshold" in lines[i] and "Converged" in lines[i]:
            header = i
    if header < 0:
        return []
    records: List[Tuple[int, str]] = [(header, lines[header].rstrip())]
    j = header + 1
    while j < end and j <= header + 8:
        if any(name in lines[j] for name in _OPT_ROW_NAMES):
            records.append((j, lines[j].rstrip()))
        elif j > header + 1:
            break
        j += 1
    return records

def _optimization_completion_records(lines: Sequence[str], start: int, end: int) -> List[Tuple[int, str]]:
    records: List[Tuple[int, str]] = []
    for i in range(start, end):
        if any(k in lines[i] for k in ("Optimization completed", "-- Stationary point found.", "Optimization stopped")):
            records.append((i, lines[i].rstrip()))
    return records

def _final_optimization_minimal_summary(lines: Sequence[str], start: int, end: int) -> str:
    records: List[Tuple[int, str]] = []
    scf = _latest_scf_record(lines, start, end)
    if scf is not None:
        records.append(scf)
    records.extend(_latest_optimization_table_records(lines, start, end))
    records.extend(_optimization_completion_records(lines, start, end))
    return _format_summary_lines(_ordered_unique_records(records))

def _job_header_records(
    lines: Sequence[str],
    start: int,
    end: int,
    route_lines: Sequence[str],
    title: object | None,
) -> List[Tuple[int, str]]:
    records: List[Tuple[int, str]] = []
    title_text = str(title or "").strip()

    # Route and title are dashed-line blocks in Gaussian output.  Use their real
    # line positions so summaries follow the original log order.
    route_done = False
    for i, j, block in _dash_blocks(lines, start, end, max_scan=1000):
        if not route_done and any(line.lstrip().startswith("#") for line in block):
            for k in range(i + 1, j):
                if lines[k].strip():
                    records.append((k, lines[k].rstrip()))
            route_done = True
            continue

        if route_done and title_text:
            cleaned = [line.rstrip() for line in block if line.strip()]
            if _line_block_text(cleaned) == title_text:
                for k in range(i + 1, j):
                    if lines[k].strip():
                        records.append((k, lines[k].rstrip()))
                break

    # Fallback for truncated/nonstandard logs where the dashed blocks were not
    # captured.  This keeps route lines and the title available in the summary.
    if not any(line.lstrip().startswith("#") for _idx, line in records):
        first_route = -1
        for i in range(start, min(end, start + 500)):
            if lines[i].lstrip().startswith("#"):
                first_route = i
                break

        if first_route >= 0:
            j = first_route
            while j < end and lines[j].strip():
                records.append((j, lines[j].rstrip()))
                j += 1
            if title_text:
                records.append((j + 1, title_text))

    return records

def _job_header_summary_records(
    lines: Sequence[str],
    start: int,
    end: int,
    route_lines: Sequence[str],
    title: object | None,
) -> List[Tuple[int, str]]:
    records = _job_header_records(lines, start, end, route_lines, title)
    for i in range(start, end):
        if _CHARGE_MULT_RE.match(lines[i]):
            records.append((i, lines[i].rstrip()))
    return records

def _job_termination_records(lines: Sequence[str], start: int, end: int) -> List[Tuple[int, str]]:
    return [(i, lines[i].rstrip()) for i in range(start, end) if _is_termination_summary_line(lines[i])]

def _append_text_as_virtual_records(records: List[Tuple[int, str]], text: str, base_index: int) -> None:
    for offset, line in enumerate(text.splitlines()):
        if line.strip():
            records.append((base_index + offset, line.rstrip()))

def _job_summary_with_header(
    job_type: str,
    lines: Sequence[str],
    start: int,
    end: int,
    route_lines: Sequence[str],
    title: object | None,
) -> str:
    # Second-level summary order:
    #   route/title/charge -> calculation result -> runtime/termination
    records = _job_header_summary_records(lines, start, end, route_lines, title)

    result_text = _extract_job_summary(job_type, lines, start, end)
    if result_text:
        _append_text_as_virtual_records(records, result_text, end + 1)

    termination = _job_termination_records(lines, start, end)
    for offset, (_idx, line) in enumerate(termination):
        records.append((end + 10_000 + offset, line))

    return _format_summary_lines(_ordered_unique_records(records), title=title)

def _capture_after_key_records(
    lines: Sequence[str],
    start: int,
    end: int,
    key: str,
    max_lines: int = 8,
) -> List[Tuple[int, str]]:
    for i in range(start, end):
        if key not in lines[i]:
            continue
        records: List[Tuple[int, str]] = []
        j = i
        while j < end and len(records) < max_lines:
            records.append((j, lines[j].rstrip()))
            if j > i and not lines[j].strip() and len(records) > 2:
                break
            j += 1
        return records
    return []

def _frequency_mode_rows(lines: Sequence[str], start: int, end: int) -> List[Tuple[int, str, List[str]]]:
    """Return frequency table rows as (line_index, label, column_values).

    Gaussian often prints three modes per block.  A frequency-mode tree item must
    show only the selected column, not all modes from the block.
    """
    keys = (
        "Frequencies --",
        "Red. masses --",
        "Frc consts  --",
        "IR Inten    --",
        "Raman Activ --",
    )
    rows: List[Tuple[int, str, List[str]]] = []
    for i in range(start, end):
        line = lines[i]
        for key in keys:
            if key not in line:
                continue
            left, right = line.split("--", 1)
            label = f"{left.rstrip()} --"
            rows.append((i, label, right.split()))
            break
    return rows

def _frequency_mode_summary_text(lines: Sequence[str], start: int, end: int, column: int) -> str:
    out: List[str] = []
    for _idx, label, values in _frequency_mode_rows(lines, start, end):
        if 0 <= column < len(values):
            out.append(f"{label:<16} {values[column]}")
    return "\n".join(out).rstrip()

def _frequency_column_float(lines: Sequence[str], start: int, end: int, label_prefix: str, column: int) -> Optional[float]:
    """Return one numeric value from a Gaussian frequency block row.

    Gaussian usually prints three modes per block.  This helper extracts the
    column-specific values for IR/Raman/supplementary spectrum plotting without
    changing the existing summary text path.
    """
    for _idx, label, values in _frequency_mode_rows(lines, start, end):
        if not label.strip().startswith(label_prefix):
            continue
        if 0 <= column < len(values):
            return _safe_float_token(values[column])
    return None

def _parse_dipole_moments(lines: Sequence[str], start: int, end: int) -> List[dict]:
    moments: List[dict] = []
    for i in range(start, end):
        if "Dipole moment" not in lines[i] or "Debye" not in lines[i]:
            continue
        for j in range(i + 1, min(end, i + 8)):
            m = re.search(
                r"X=\s*([-+]?\d+(?:\.\d*)?(?:[DEde][-+]?\d+)?)\s+"
                r"Y=\s*([-+]?\d+(?:\.\d*)?(?:[DEde][-+]?\d+)?)\s+"
                r"Z=\s*([-+]?\d+(?:\.\d*)?(?:[DEde][-+]?\d+)?)\s+"
                r"Tot=\s*([-+]?\d+(?:\.\d*)?(?:[DEde][-+]?\d+)?)",
                lines[j],
            )
            if not m:
                continue
            try:
                x, y, z, total = [float(v.replace("D", "E").replace("d", "e")) for v in m.groups()]
            except Exception:
                continue
            moments.append({"line_index": i, "x": x, "y": y, "z": z, "total": total, "unit": "Debye"})
            break
    return moments

def _dipole_moment_text(moment: Optional[dict]) -> str:
    if not moment:
        return "Dipole moment は検出されませんでした。"
    try:
        return (
            "Dipole moment / Debye\n"
            f"  X: {float(moment.get('x', 0.0)): .6f}\n"
            f"  Y: {float(moment.get('y', 0.0)): .6f}\n"
            f"  Z: {float(moment.get('z', 0.0)): .6f}\n"
            f"  Tot: {float(moment.get('total', 0.0)): .6f}"
        )
    except Exception:
        return str(moment)

def _charges_text(charges: Sequence[float], label: str = "Mulliken charges") -> str:
    if not charges:
        return f"{label} は検出されませんでした。"
    out = [label, "", f"{'Atom':>5s}  {'Charge':>12s}"]
    for i, q in enumerate(charges, start=1):
        try:
            out.append(f"{i:5d}  {float(q):12.6f}")
        except Exception:
            out.append(f"{i:5d}  {q}")
    return "\n".join(out).rstrip()

def _parse_nmr_shieldings(lines: Sequence[str], start: int, end: int) -> List[dict]:
    rows: List[dict] = []
    pat = re.compile(
        r"^\s*(?P<index>\d+)\s+(?P<symbol>[A-Za-z]{1,2})\s+"
        r"Isotropic\s*=\s*(?P<iso>[-+]?\d+(?:\.\d*)?(?:[DEde][-+]?\d+)?)"
        r".*?Anisotropy\s*=\s*(?P<ani>[-+]?\d+(?:\.\d*)?(?:[DEde][-+]?\d+)?)",
        re.IGNORECASE,
    )
    for i in range(start, end):
        m = pat.match(lines[i])
        if not m:
            continue
        try:
            rows.append({
                "atom_index": int(m.group("index")),
                "symbol": m.group("symbol"),
                "isotropic": float(m.group("iso").replace("D", "E").replace("d", "e")),
                "anisotropy": float(m.group("ani").replace("D", "E").replace("d", "e")),
                "line_index": i,
            })
        except Exception:
            continue
    return rows

def _nmr_shieldings_text(rows: Sequence[dict]) -> str:
    if not rows:
        return "NMR shielding は検出されませんでした。"
    out = ["NMR shielding", "", f"{'Atom':>5s}  {'Sym':>3s}  {'Isotropic':>12s}  {'Anisotropy':>12s}"]
    for row in rows:
        try:
            out.append(
                f"{int(row.get('atom_index', 0)):5d}  {str(row.get('symbol', '')):>3s}  "
                f"{float(row.get('isotropic')):12.4f}  {float(row.get('anisotropy')):12.4f}"
            )
        except Exception:
            out.append(str(row))
    return "\n".join(out).rstrip()

def _gaussian_general_info_records(lines: Sequence[str], start: int, end: int) -> List[Tuple[int, str]]:
    """Collect file/job-level general information in original Gaussian log order."""
    keys = (
        "Charge =",
        "Multiplicity =",
        "Symmetry turned off",
        "Stoichiometry",
        "Framework group",
        "Deg. of freedom",
        "Full point group",
        "Largest Abelian subgroup",
        "Largest concise Abelian subgroup",
        "Standard basis:",
        "symmetry adapted cartesian basis functions",
        "symmetry adapted basis functions",
        "basis functions,",
        "alpha electrons",
        "beta electrons",
        "nuclear repulsion energy",
        "NAtoms=",
        "Job cpu time:",
        "Elapsed time:",
        "File lengths",
        "Normal termination of Gaussian",
        "Error termination",
        "Erroneous write",
    )
    records: List[Tuple[int, str]] = []
    for i in range(start, end):
        line = lines[i]
        if _CHARGE_MULT_RE.match(line) or any(key in line for key in keys):
            records.append((i, line.rstrip()))
    return records

def _gaussian_symmetry_info_block_records(lines: Sequence[str], start: int, end: int) -> List[Tuple[int, str]]:
    records: List[Tuple[int, str]] = []
    for i in range(start, end):
        line = lines[i]
        if _is_symmetry_summary_line(line):
            records.append((i, line.rstrip()))
        if records and "NAtoms=" in line:
            break
    return records

def _gaussian_basis_info_records(lines: Sequence[str], start: int, end: int) -> List[Tuple[int, str]]:
    records: List[Tuple[int, str]] = []
    for i in range(start, end):
        line = lines[i]
        if _is_basis_summary_line(line):
            records.append((i, line.rstrip()))
        if records and "NAtoms=" in line:
            break
    return records

def _gaussian_step_context_records(lines: Sequence[str], start: int, end: int) -> List[Tuple[int, str]]:
    """Collect third-level context information shown for optimization/IRC structures."""
    records: List[Tuple[int, str]] = []
    records.extend(_gaussian_symmetry_info_block_records(lines, start, end))
    records.extend(_gaussian_basis_info_records(lines, start, end))
    return records

def _ordered_file_job_summary_lines(
    lines: Sequence[str],
    start: int,
    end: int,
    route_lines: Sequence[str],
    title: str,
) -> List[str]:
    records = _job_header_records(lines, start, end, route_lines, title)
    records.extend(_gaussian_general_info_records(lines, start, end))
    return _ordered_unique_records(records)

def _ordered_job_result_summary_lines(job_type: str, lines: Sequence[str], start: int, end: int) -> List[str]:
    if job_type in {"構造最適化", "IRC"}:
        summary = _final_optimization_minimal_summary(lines, start, end)
        return summary.splitlines() if summary else []

    records: List[Tuple[int, str]] = []
    include_td = job_type in {"TD-DFT", "TD-DFT構造最適化"}
    include_freq = job_type == "振動数計算"
    include_opt_like = job_type in {"構造最適化", "IRC", "TD-DFT構造最適化", "振動数計算"}

    i = start
    while i < end:
        line = lines[i]
        if "SCF Done:" in line:
            records.append((i, line.rstrip()))
        elif "Electronic spatial extent" in line and job_type == "エネルギー計算":
            records.extend(_capture_after_key_records(lines, i, end, "Electronic spatial extent", max_lines=4))
        elif "Dipole moment" in line and job_type == "エネルギー計算":
            records.extend(_capture_after_key_records(lines, i, end, "Dipole moment", max_lines=8))
        elif "Cartesian Forces:" in line and include_opt_like:
            records.append((i, line.rstrip()))
        elif "Item" in line and "Value" in line and "Threshold" in line and "Converged" in line and include_opt_like:
            records.append((i, line.rstrip()))
            j = i + 1
            while j < end and j <= i + 8:
                if any(name in lines[j] for name in _OPT_ROW_NAMES):
                    records.append((j, lines[j].rstrip()))
                elif records and j > i + 1:
                    break
                j += 1
        elif "Predicted change in Energy" in line and include_opt_like:
            records.append((i, line.rstrip()))
        elif any(k in line for k in ("Optimization completed", "-- Stationary point found.", "Optimization stopped")) and include_opt_like:
            records.append((i, line.rstrip()))
        elif include_freq and _is_thermo_summary_line(line):
            records.append((i, line.rstrip()))
        elif include_td and "Excitation energies and oscillator strengths" in line:
            td_block = _extract_td_block(lines, i, end, max_states=20, max_lines=320)
            _append_block_records(records, i, td_block)
        i += 1

    return _ordered_unique_records(records)

def _ordered_step_summary(
    lines: Sequence[str],
    start: int,
    end: int,
    orient_pos: int,
    next_orient: int,
    job_type: str,
    *,
    context_records: Sequence[Tuple[int, str]] | None = None,
) -> str:
    # Use the current-structure block first.  Looking too far before orient_pos
    # can pick up the previous step's convergence table and duplicate it.
    begin = orient_pos
    finish = min(end, next_orient)
    records: List[Tuple[int, str]] = []

    if job_type in {"構造最適化", "IRC", "TD-DFT構造最適化"}:
        records.extend(context_records if context_records is not None else _gaussian_step_context_records(lines, start, end))

    for i in range(begin, finish):
        line = lines[i]
        if "SCF Done:" in line:
            records.append((i, line.rstrip()))
        elif "Cartesian Forces:" in line:
            records.append((i, line.rstrip()))
        elif "Item" in line and "Value" in line and "Threshold" in line and "Converged" in line:
            records.append((i, line.rstrip()))
            j = i + 1
            while j < finish and j <= i + 8:
                if any(name in lines[j] for name in _OPT_ROW_NAMES):
                    records.append((j, lines[j].rstrip()))
                elif j > i + 1:
                    break
                j += 1
        elif "Predicted change in Energy" in line:
            records.append((i, line.rstrip()))
        elif "NET REACTION COORDINATE UP TO THIS POINT" in line:
            records.append((i, line.rstrip()))
        elif any(k in line for k in ("Optimization completed", "-- Stationary point found.", "Optimization stopped")):
            records.append((i, line.rstrip()))
        elif "Excitation energies and oscillator strengths" in line:
            td_block = _extract_td_block(lines, i, finish, max_states=20, max_lines=260)
            _append_block_records(records, i, td_block)

    # Final optimization structures may be written after the final convergence
    # report.  If the forward block has no SCF/convergence information, fall back
    # to the immediately preceding local window, but only take the latest table.
    if not any("SCF Done:" in line or _is_convergence_summary_line(line) for _idx, line in records):
        fallback_start = max(start, orient_pos - 180)
        scf = _latest_scf_record(lines, fallback_start, orient_pos)
        if scf is not None:
            records.append(scf)
        records.extend(_latest_optimization_table_records(lines, fallback_start, orient_pos))
        records.extend(_optimization_completion_records(lines, fallback_start, orient_pos))

    return _format_summary_lines(_ordered_unique_records(records))

def _gaussian_route_title(lines: Sequence[str], start: int, end: int) -> str:
    # Per Gaussian output: title section is the block between two dashed lines after
    # the route section.  Skip route blocks and charge/multiplicity lines.
    route_end = start
    for i, j, block in _dash_blocks(lines, start, end, max_scan=1000):
        if any(line.lstrip().startswith("#") for line in block):
            route_end = j + 1
            break

    for _i, _j, block in _dash_blocks(lines, route_end, end, max_scan=800):
        cleaned = [line.rstrip() for line in block if line.strip()]
        if not cleaned:
            continue
        text = _line_block_text(cleaned)
        if not text or text.lstrip().startswith("#"):
            continue
        if any(_CHARGE_MULT_RE.match(line) for line in cleaned):
            continue
        if "Symbolic Z-matrix" in text or "Input orientation" in text or "Standard orientation" in text:
            continue
        return text

    # Fallback: first non-empty line after route and before Charge.
    saw_route = False
    saw_blank_after_route = False
    for i in range(start, min(end, start + 500)):
        line = lines[i]
        if line.lstrip().startswith("#"):
            saw_route = True
            continue
        if saw_route and not line.strip():
            saw_blank_after_route = True
            continue
        if saw_route and saw_blank_after_route and line.strip():
            if _CHARGE_MULT_RE.match(line):
                return ""
            return line.strip()
    return ""

def _extract_charge_multiplicity(lines: Sequence[str], start: int, end: int) -> str:
    for i in range(start, end):
        m = _CHARGE_MULT_RE.match(lines[i])
        if m:
            return f"Charge = {int(m.group(1)):2d} Multiplicity = {int(m.group(2))}"
    return ""

def _parse_scf_line(line: str) -> Optional[dict]:
    m = _SCF_RE.search(line)
    if not m:
        return None
    energy = _safe_float_token(m.group("energy"))
    if energy is None:
        return None
    return {
        "method": m.group("method"),
        "energy": energy,
        "cycles": int(m.group("cycles")),
        "line": line.rstrip(),
    }

def _extract_scf_energy(line: str) -> Optional[float]:
    parsed = _parse_scf_line(line)
    return float(parsed["energy"]) if parsed else None

def _extract_td_block(lines: Sequence[str], start: int, end: int, max_states: int = 20, max_lines: int = 320) -> List[str]:
    block: List[str] = []
    in_block = False
    state_count = 0
    for i in range(start, end):
        line = lines[i]
        if "Excitation energies and oscillator strengths" in line:
            in_block = True
            block.append(line.rstrip())
            continue
        if not in_block:
            continue
        if re.match(r"\s*Excited State\s+\d+:", line):
            state_count += 1
            if state_count > max_states:
                break
        if any(stop in line for stop in ("SavETr:", "Leave Link", "Population analysis", "Molecular Orbital Coefficients")) and state_count > 0:
            block.append(line.rstrip())
            break
        block.append(line.rstrip())
        if len(block) >= max_lines:
            block.append("... (TD-DFT output omitted)")
            break
    return block

_TD_STATE_RE = re.compile(
    r"Excited\s+State\s+(\d+):.*?"
    r"([-+]?\d+(?:\.\d*)?(?:[DEde][-+]?\d+)?)\s+eV\s+"
    r"([-+]?\d+(?:\.\d*)?(?:[DEde][-+]?\d+)?)\s+nm\s+"
    r"f=([-+]?\d+(?:\.\d*)?(?:[DEde][-+]?\d+)?)"
)

def _parse_td_states(lines: Sequence[str], start: int, end: int) -> List[dict]:
    states: List[dict] = []
    for i in range(start, end):
        m = _TD_STATE_RE.search(lines[i])
        if not m:
            continue
        try:
            states.append({
                "index": int(m.group(1)),
                "energy_ev": float(m.group(2).replace("D", "E").replace("d", "e")),
                "wavelength_nm": float(m.group(3).replace("D", "E").replace("d", "e")),
                "oscillator_strength": float(m.group(4).replace("D", "E").replace("d", "e")),
                "line": lines[i].rstrip(),
            })
        except ValueError:
            continue
    return states

def _extract_step_summary(
    lines: Sequence[str],
    start: int,
    end: int,
    orient_pos: int,
    next_orient: int,
    job_type: str,
    *,
    context_records: Sequence[Tuple[int, str]] | None = None,
) -> str:
    return _ordered_step_summary(
        lines, start, end, orient_pos, next_orient, job_type, context_records=context_records
    )

def _parse_frequency_displacements(
    lines: Sequence[str],
    start: int,
    end: int,
    n_modes: int,
) -> List[List[Tuple[float, float, float]]]:
    """Parse the normal-coordinate columns following a Gaussian frequency block.

    Gaussian prints displacement columns after the "Atom  AN" header, usually
    three modes at a time:
        Atom  AN      X      Y      Z        X      Y      Z ...
    """
    modes: List[List[Tuple[float, float, float]]] = [[] for _ in range(n_modes)]
    header_index = -1
    for i in range(start, end):
        if "Atom  AN" in lines[i]:
            header_index = i
            break
    if header_index < 0:
        return modes

    j = header_index + 1
    while j < end:
        parts = lines[j].split()
        if len(parts) < 2 + 3 * n_modes:
            break
        if not parts[0].lstrip("-").isdigit():
            break
        for mode_idx in range(n_modes):
            base = 2 + 3 * mode_idx
            vals = [
                _safe_float_token(parts[base]),
                _safe_float_token(parts[base + 1]),
                _safe_float_token(parts[base + 2]),
            ]
            if all(v is not None for v in vals):
                modes[mode_idx].append((float(vals[0]), float(vals[1]), float(vals[2])))
        j += 1
    return modes

def _parse_frequencies(lines: Sequence[str], start: int, end: int) -> List[dict]:
    modes: List[dict] = []
    i = start
    while i < end:
        line = lines[i]
        if "Frequencies --" not in line:
            i += 1
            continue

        block_end = end
        for j in range(i + 1, end):
            if "Frequencies --" in lines[j] or "Thermochemistry" in lines[j] or "Normal termination" in lines[j]:
                block_end = j
                break

        freq_vals = [_safe_float_token(x) for x in line.split("--", 1)[1].split()]
        freq_vals = [x for x in freq_vals if x is not None]
        displacements = _parse_frequency_displacements(lines, i, block_end, len(freq_vals))

        for column, v in enumerate(freq_vals):
            idx = len(modes) + 1
            summary = _frequency_mode_summary_text(lines, i, block_end, column)
            mode_vectors = displacements[column] if column < len(displacements) else []
            ir_intensity = _frequency_column_float(lines, i, block_end, "IR Inten", column)
            raman_activity = _frequency_column_float(lines, i, block_end, "Raman Activ", column)
            reduced_mass = _frequency_column_float(lines, i, block_end, "Red. masses", column)
            force_constant = _frequency_column_float(lines, i, block_end, "Frc consts", column)
            mode = {
                "index": idx,
                "frequency": float(v),
                "summary": summary,
                "displacements": mode_vectors,
            }
            if ir_intensity is not None:
                mode["ir_intensity"] = float(ir_intensity)
            if raman_activity is not None:
                mode["raman_activity"] = float(raman_activity)
            if reduced_mass is not None:
                mode["reduced_mass"] = float(reduced_mass)
            if force_constant is not None:
                mode["force_constant"] = float(force_constant)
            modes.append(mode)

        i = max(block_end, i + 1)
    return modes

def _parse_scf_history(lines: Sequence[str], start: int, end: int) -> List[dict]:
    history: List[dict] = []
    for i in range(start, end):
        parsed = _parse_scf_line(lines[i])
        if parsed is None:
            continue
        record = dict(parsed)
        record["step"] = len(history) + 1
        record["line_index"] = i
        history.append(record)
    return history

def _scf_history_text(history: Sequence[dict]) -> str:
    if not history:
        return "SCF履歴は検出されませんでした。"
    out = ["SCF energy history", "", f"{'Step':>5s}  {'Energy / Hartree':>18s}  {'Cycles':>6s}  Method"]
    for rec in history:
        try:
            out.append(
                f"{int(rec.get('step', 0)):5d}  {float(rec.get('energy')):18.10f}  {int(rec.get('cycles', 0)):6d}  {rec.get('method', '')}"
            )
        except Exception:
            out.append(str(rec.get("line") or rec))
    return "\n".join(out).rstrip()

def _parse_optimization_history(lines: Sequence[str], start: int, end: int) -> List[dict]:
    rows: List[dict] = []
    current_step: Optional[dict] = None
    for i in range(start, end):
        line = lines[i]
        if "Item" in line and "Value" in line and "Threshold" in line and "Converged" in line:
            current_step = {"step": len(rows) + 1, "line_index": i, "thresholds": [], "predicted_change": None, "message": ""}
            rows.append(current_step)
            continue
        if current_step is not None and any(name in line for name in _OPT_ROW_NAMES):
            parts = line.split()
            if len(parts) >= 5:
                try:
                    current_step["thresholds"].append({
                        "name": " ".join(parts[:-3]),
                        "value": float(parts[-3].replace("D", "E")),
                        "threshold": float(parts[-2].replace("D", "E")),
                        "ok": parts[-1].upper().startswith("Y"),
                    })
                except Exception:
                    current_step["thresholds"].append({"raw": line.rstrip()})
            continue
        if current_step is not None and "Predicted change in Energy" in line:
            value = None
            m = re.search(r"=\s*([-+]?\d+(?:\.\d*)?(?:[DEde][-+]?\d+)?)", line)
            if m:
                value = _safe_float_token(m.group(1))
            current_step["predicted_change"] = value
            continue
        if current_step is not None and any(k in line for k in ("Optimization completed", "-- Stationary point found.", "Optimization stopped")):
            current_step["message"] = line.strip()
    return rows

def _optimization_history_text(history: Sequence[dict]) -> str:
    if not history:
        return "最適化/Scan/IRCの収束履歴は検出されませんでした。"
    out = ["Optimization / scan convergence history"]
    for rec in history:
        out.append("")
        out.append(f"Step {int(rec.get('step', 0))}")
        thresholds = rec.get("thresholds") or []
        for th in thresholds:
            if "raw" in th:
                out.append(f"  {th['raw']}")
                continue
            mark = "YES" if th.get("ok") else "NO"
            try:
                out.append(f"  {th.get('name', ''):<22s} {float(th.get('value')):12.5g} / {float(th.get('threshold')):12.5g}  {mark}")
            except Exception:
                out.append(f"  {th}")
        if rec.get("predicted_change") is not None:
            out.append(f"  Predicted dE: {float(rec['predicted_change']):.6g}")
        if rec.get("message"):
            out.append(f"  {rec['message']}")
    return "\n".join(out).rstrip()



def _parse_gaussian_messages(lines: Sequence[str], start: int, end: int) -> List[dict]:
    keys = (
        "Error termination",
        "Erroneous write",
        "Convergence failure",
        "SCF has not converged",
        "Convergence criterion not met",
        "Warning",
        "WARNING",
        "Imaginary frequencies",
        "failed",
        "Failed",
    )
    messages: List[dict] = []
    has_normal_termination = False
    has_error_termination = False
    for i in range(start, end):
        line = lines[i].rstrip()
        if not line:
            continue
        if "Normal termination of Gaussian" in line:
            has_normal_termination = True
        if "Error termination" in line or "Erroneous write" in line:
            has_error_termination = True
        if any(key in line for key in keys):
            severity = "error" if any(k in line for k in ("Error termination", "Erroneous write", "failed", "Failed")) else "warning"
            messages.append({"line_index": i, "severity": severity, "text": line})
    if not has_normal_termination and not has_error_termination and end >= len(lines):
        messages.append({
            "line_index": max(start, end - 1),
            "severity": "warning",
            "code": "incomplete_job",
            "text": "Gaussian job has no normal/error termination marker; the calculation may still be running or the file may be truncated.",
        })
    return messages



def _extract_job_summary(job_type: str, lines: Sequence[str], start: int, end: int) -> str:
    return _format_summary_lines(_ordered_job_result_summary_lines(job_type, lines, start, end))

def _file_summary(file_name: str, job_summaries: Sequence[dict]) -> str:
    """Build file-level Gaussian summary.

    First layer summary intentionally omits Stoichiometry, detailed point-group
    information and basis-function information.  Those details are shown in the
    third-level structure summaries instead.
    """
    out: List[str] = [f"File: {file_name}"]
    for job in job_summaries:
        out.append("")
        out.append("-" * 30)
        out.append(f"Job {job['job_index']}: {_job_type_label(str(job['job_type']))}")

        raw_lines = job.get("file_summary_lines") or []
        filtered: List[str] = []
        for line in raw_lines:
            if _is_symmetry_summary_line(line):
                continue
            if _is_basis_summary_line(line):
                continue
            filtered.append(line)

        formatted = _format_summary_lines(filtered, title=str(job.get("job_title") or ""))
        if formatted:
            out.append(formatted)

    return "\n".join(out).strip()

def _shared_gaussian_job_metadata(
    *,
    path: str,
    job_index: int,
    job_type: str,
    calculation_type: str,
    calculation_type_label: str,
    calculation_type_source: str,
    route_keywords: Sequence[str],
    requested_analyses: Sequence[str],
    stability_mode: str,
    stability_mode_label: str,
    termination_status: str,
    termination_line_index: int | None,
    termination_message: str,
    title: object | None,
    route_text: str,
    charge_mult: str,
    file_summary_lines: Sequence[str],
    job_summary: str,
    frequencies: Any,
    frequency_preview_modes: Sequence[dict],
    frequency_preview_truncated: bool,
    td_states: Any,
    td_states_summary: Any,
    scf_history: Any,
    scf_history_summary: Any,
    optimization_history: Sequence[dict],
    optimization_history_summary: Any,
    gaussian_messages: Any,
    gaussian_messages_summary: Any,
    dipole_moment: Any,
    dipole_moment_summary: Any,
    nmr_shieldings: Sequence[dict],
    nmr_shieldings_summary: Any,
    orbital_analysis: Any,
) -> tuple[dict[str, Any], Any]:
    title_text = str(title or "").strip()
    shared = {
        "file_path": path,
        "job_index": job_index,
        "job_type": job_type,
        "calculation_type": calculation_type,
        "calculation_type_label": calculation_type_label,
        "calculation_type_source": calculation_type_source,
        "route_keywords": tuple(route_keywords),
        "requested_analyses": tuple(requested_analyses),
        "stability_mode": stability_mode,
        "stability_mode_label": stability_mode_label,
        "termination_status": termination_status,
        "termination_status_label": _termination_status_label(termination_status),
        "termination_line_index": termination_line_index,
        "termination_message": termination_message,
        "job_title": title_text,
        "route_text": route_text,
        "charge_multiplicity": charge_mult,
        "file_summary_lines": list(file_summary_lines),
        "job_summary": job_summary,
        "frequencies": frequencies,
        "frequency_preview_modes": list(frequency_preview_modes),
        "frequency_preview_limit": 3,
        "frequency_preview_truncated": bool(frequency_preview_truncated),
        "td_states": td_states,
        "td_states_summary": td_states_summary,
        "scf_history": scf_history,
        "scf_history_summary": scf_history_summary,
        "optimization_history": list(optimization_history),
        "optimization_history_summary": optimization_history_summary,
        "gaussian_messages": gaussian_messages,
        "gaussian_messages_summary": gaussian_messages_summary,
        "lazy_gaussian_sections": True,
        "dipole_moment_debye": dipole_moment,
        "dipole_moment_summary": dipole_moment_summary,
        "nmr_shieldings": list(nmr_shieldings),
        "nmr_shieldings_summary": nmr_shieldings_summary,
        "orbital_analysis": orbital_analysis,
    }
    return shared, GaussianSharedMetadata(shared)


def _read_gaussian_job_structures(path: str, lines: Sequence[str], job_index: int, start: int, end: int, options: DocumentLoadOptions | None = None) -> Tuple[List[Molecule], dict]:
    opts = coerce_load_options(options)
    with startup_span("gaussian.job_index", path=str(path), job_index=job_index, line_start=start, line_end=end), perf_span("core.gaussian_log.parse_job.header", path=str(path), job_index=job_index):
        header_index = _gaussian_header_offset_index(lines, start, end)
        route_lines = list(header_index.get("route_lines") or [])
        route_text = str(header_index.get("route_text") or _compact_route_lines(route_lines))
        title = str(header_index.get("title") or "").strip()
        charge_mult = str(header_index.get("charge_multiplicity") or "")
        with startup_span("gaussian.single_pass_index", path=str(path), job_index=job_index):
            job_index_data = build_gaussian_job_index(
                lines,
                start,
                end,
                route_text=route_text,
                optimization_row_names=_OPT_ROW_NAMES,
                completed_by_following_job=end < len(lines),
            )
        job_type = job_index_data.job_type
        file_summary_lines = _ordered_file_job_summary_lines(lines, start, end, route_lines, title)
        job_summary = _job_summary_with_header(job_type, lines, start, end, route_lines, title)

    # Compatibility trace names now describe indexed record lookup rather than
    # repeated whole-job scans.  Counts make the new behavior explicit.
    for span_name, count in (
        ("gaussian.index_orientations", len(job_index_data.orientation_positions)),
        ("gaussian.index_scf", len(job_index_data.scf_records)),
        ("gaussian.index_forces", len(job_index_data.force_header_positions)),
        ("gaussian.index_mulliken", len(job_index_data.mulliken_tables)),
    ):
        with startup_span(span_name, path=str(path), job_index=job_index, indexed_count=count):
            pass

    with startup_span("gaussian.lazy_payloads", path=str(path), job_index=job_index, job_type=job_type), perf_span("core.gaussian_log.parse_job.lazy_payloads", path=str(path), job_index=job_index):
        has_frequencies = _route_requests_frequency(route_text, job_type)
        frequencies = _lazy_gaussian_list(path, start, end, "frequencies", job_type=job_type) if has_frequencies else []
        frequency_preview_modes, frequency_preview_truncated = (
            parse_frequency_preview(lines, start, end, limit=3) if has_frequencies else ([], False)
        )
        td_states = _lazy_gaussian_list(path, start, end, "td_states", job_type=job_type) if _route_requests_td(route_text, job_type) else []
        scf_history = _lazy_gaussian_list(path, start, end, "scf_history", job_type=job_type)
        gaussian_messages = _lazy_gaussian_list(path, start, end, "gaussian_messages", job_type=job_type)

    optimization_history: List[dict] = []
    dipole_moment = None
    nmr_shieldings: List[dict] = []
    scf_history_summary = _lazy_gaussian_text(path, start, end, "scf_history", job_type=job_type)
    optimization_history_summary = _lazy_gaussian_text(path, start, end, "optimization_history", job_type=job_type)
    gaussian_messages_summary = _lazy_gaussian_text(path, start, end, "gaussian_messages", job_type=job_type)
    td_states_summary = _lazy_gaussian_text(path, start, end, "td_states", job_type=job_type)
    dipole_moment_summary = _lazy_gaussian_text(path, start, end, "dipole_moment", job_type=job_type)
    nmr_shieldings_summary = _lazy_gaussian_text(path, start, end, "nmr_shieldings", job_type=job_type)
    orbital_analysis = _lazy_gaussian_dict(path, start, end, "orbital_analysis", job_type=job_type) if job_index_data.has_orbital_analysis else {}
    shared_metadata, shared_metadata_view = _shared_gaussian_job_metadata(
        path=path,
        job_index=job_index,
        job_type=job_type,
        calculation_type=job_index_data.calculation_type,
        calculation_type_label=job_index_data.calculation_type_label,
        calculation_type_source=job_index_data.calculation_type_source,
        route_keywords=job_index_data.route_keywords,
        requested_analyses=job_index_data.requested_analyses,
        stability_mode=job_index_data.stability_mode,
        stability_mode_label={"check": "Check", "optimize": "Optimize wavefunction"}.get(job_index_data.stability_mode, ""),
        termination_status=job_index_data.termination_status,
        termination_line_index=job_index_data.termination_line_index,
        termination_message=job_index_data.termination_message,
        title=title,
        route_text=route_text,
        charge_mult=charge_mult,
        file_summary_lines=file_summary_lines,
        job_summary=job_summary,
        frequencies=frequencies,
        frequency_preview_modes=frequency_preview_modes,
        frequency_preview_truncated=frequency_preview_truncated,
        td_states=td_states,
        td_states_summary=td_states_summary,
        scf_history=scf_history,
        scf_history_summary=scf_history_summary,
        optimization_history=optimization_history,
        optimization_history_summary=optimization_history_summary,
        gaussian_messages=gaussian_messages,
        gaussian_messages_summary=gaussian_messages_summary,
        dipole_moment=dipole_moment,
        dipole_moment_summary=dipole_moment_summary,
        nmr_shieldings=nmr_shieldings,
        nmr_shieldings_summary=nmr_shieldings_summary,
        orbital_analysis=orbital_analysis,
    )
    context_records = tuple(_gaussian_step_context_records(lines, start, end)) if job_type in {"構造最適化", "IRC", "TD-DFT構造最適化"} else ()
    structures: List[Molecule] = []
    topology: SharedFrameTopology | None = None
    topology_segment = 0

    for ordinal, (orient_pos, next_orient) in enumerate(zip(job_index_data.orientation_positions, job_index_data.next_orientation_positions)):
        check_parser_cancelled(opts, phase="gaussian_parse_orientation", path=str(path))
        atoms, _block_end = _parse_gaussian_orientation_block(lines, orient_pos + 1)
        if not atoms:
            continue
        step_index = ordinal + 1
        step_summary = _extract_step_summary(
            lines,
            start,
            end,
            orient_pos,
            next_orient,
            job_type,
            context_records=context_records,
        )
        forces = job_index_data.forces_for_orientation(lines, orient_pos, next_orient, len(atoms))
        mulliken_charges = job_index_data.mulliken_charges_for(len(atoms))
        natural_population = job_index_data.natural_population_for(len(atoms))
        npa_charges = [row.charge for row in natural_population]
        charge_populations: dict[str, list[float]] = {}
        if mulliken_charges and len(mulliken_charges) == len(atoms):
            charge_populations["Mulliken"] = list(mulliken_charges)
        if npa_charges and len(npa_charges) == len(atoms):
            charge_populations["NPA"] = list(npa_charges)
        charge_population_kind = "Mulliken" if "Mulliken" in charge_populations else ("NPA" if "NPA" in charge_populations else "")
        active_charges = charge_populations.get(charge_population_kind, [])
        charge_population_label = f"{charge_population_kind} charges" if charge_population_kind else ""
        if active_charges and len(active_charges) == len(atoms):
            for atom, charge in zip(atoms, active_charges):
                atom.charge = float(charge)
        latest_energy = job_index_data.energy_for_orientation(orient_pos, next_orient)
        frame_started = startup_timer()
        tree_kind = "gaussian_step" if job_type in {"構造最適化", "IRC", "TD-DFT構造最適化"} else "gaussian_job_final"
        metadata = dict(shared_metadata)
        metadata.update({
            "tree_kind": tree_kind,
            "job_display_title": title or f"{Path(path).name} job {job_index}",
            "step_summary": step_summary,
            "optimization_step": step_index,
            "step_index": step_index,
            "irc_step": step_index if job_type == "IRC" else None,
            "energies_hartree": job_index_data.energy_history_before(orient_pos),
            "latest_energy_hartree": latest_energy,
            "optimization_thresholds": job_index_data.thresholds_for_orientation(ordinal),
            "forces_hartree_per_bohr": forces,
            "mulliken_charges": mulliken_charges,
            "charge_populations": charge_populations,
            "charge_population_kind": charge_population_kind,
            "charge_population_label": charge_population_label,
            "charge_population_summary": _charges_text(active_charges, charge_population_label or "Atomic charges"),
            "natural_population_analysis": [
                {
                    "symbol": row.symbol,
                    "atom_number": row.atom_number,
                    "charge": row.charge,
                    "core": row.core,
                    "valence": row.valence,
                    "rydberg": row.rydberg,
                    "total": row.total,
                }
                for row in natural_population
            ],
            "gaussian_job_shared_metadata": shared_metadata_view,
            "gaussian_job_indexed": True,
        })
        metadata["coordinate_title"] = gaussian_structure_short_title(metadata, fallback_index=step_index)
        metadata.setdefault("display_title", metadata["coordinate_title"])
        if job_index_data.has_orbital_analysis:
            metadata["orbital_analysis"] = _lazy_gaussian_dict(
                path,
                start,
                end,
                "orbital_analysis",
                job_type=job_type,
                extra={"total_energy_hartree": latest_energy},
            )
        comment = title or f"Job {job_index} Step {step_index}"
        name = f"{Path(path).name} job {job_index} step {step_index}"
        mol = Molecule(name=name, path=path, atoms=atoms, source_format="gaussian_log", comment=comment, read_only=True, metadata=metadata)
        startup_duration("gaussian.build_frame", frame_started, path=str(path), job_index=job_index, step_index=step_index, atom_count=len(atoms))
        records = atom_records(atoms)
        has_following_frame = ordinal + 1 < len(job_index_data.orientation_positions)
        compatible = False
        if topology is not None:
            with startup_span(
                "frame_topology.compatibility",
                source_format="gaussian_log",
                job_index=job_index,
                step_index=step_index,
                atom_count=len(atoms),
            ):
                compatible = topology.is_compatible(records)
        if topology is not None and compatible:
            finalize_started = startup_timer()
            with startup_span(
                "frame_topology.shared",
                source_format="gaussian_log",
                job_index=job_index,
                step_index=step_index,
                atom_count=len(atoms),
            ):
                shared_mol = lazy_frame_from_atoms(mol, topology, line_start=orient_pos, line_end=next_orient)
            structures.append(shared_mol)
            startup_duration(
                "gaussian.finalize_frame",
                finalize_started,
                path=str(path),
                job_index=job_index,
                step_index=step_index,
                atom_count=len(atoms),
                bond_count=len(topology.bonds),
                shared_topology=True,
            )
        else:
            finalize_started = startup_timer()
            finalized = _finalize_gaussian_molecule(mol, opts)
            topology_segment += 1
            topology = None
            if has_following_frame:
                with startup_span(
                    "frame_topology.build",
                    source_format="gaussian_log",
                    job_index=job_index,
                    step_index=step_index,
                    atom_count=len(atoms),
                ):
                    topology = SharedFrameTopology.from_molecule(finalized, segment=topology_segment)
                finalized.metadata.update({
                    "shared_topology_segment": topology_segment,
                    "shared_frame_topology_anchor": True,
                    "lazy_frame_atom_count": len(atoms),
                    "lazy_frame_bond_count": len(finalized.bonds),
                })
            structures.append(finalized)
            startup_duration(
                "gaussian.finalize_frame",
                finalize_started,
                path=str(path),
                job_index=job_index,
                step_index=step_index,
                atom_count=len(atoms),
                bond_count=len(finalized.bonds),
                shared_topology=False,
            )

    shared_metadata_started = startup_timer()
    job_meta = dict(shared_metadata)
    job_meta["gaussian_job_shared_metadata"] = shared_metadata_view
    job_meta["gaussian_job_indexed"] = True
    job_meta["shared_topology_segment_count"] = topology_segment
    startup_duration("gaussian.shared_metadata", shared_metadata_started, path=str(path), job_index=job_index, structure_count=len(structures))

    if not structures:
        return [], job_meta
    for mol in structures:
        mol.metadata["job_step_count"] = len(structures)
        mol.metadata["shared_topology_segment_count"] = topology_segment
    if job_type not in {"構造最適化", "IRC", "TD-DFT構造最適化"}:
        for mol in structures:
            mol.metadata["tree_kind"] = "gaussian_job_final"
    return structures, job_meta

def read_gaussian_log_all(path: str, options: DocumentLoadOptions | None = None) -> List[Molecule]:
    opts = coerce_load_options(options)
    with perf_span("core.gaussian_log.read_gaussian_log_all", path=str(path)):
        return _read_gaussian_log_all_impl(path, opts)

def _read_gaussian_log_all_impl(path: str, options: DocumentLoadOptions | None = None) -> List[Molecule]:
    opts = coerce_load_options(options)
    report_parser_progress(opts, "gaussian_read_text_start", current=0, total=1, path=str(path), parser="gaussian")
    check_parser_cancelled(opts, phase="gaussian_read_text_start", path=str(path))
    with startup_span("gaussian.read_text", path=str(path)), perf_span("core.gaussian_log.read_text", path=str(path)):
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    report_parser_progress(opts, "gaussian_read_text_done", current=1, total=1, path=str(path), parser="gaussian", line_count=len(lines))
    check_parser_cancelled(opts, phase="gaussian_read_text_done", path=str(path))
    all_mols: List[Molecule] = []
    job_metas: List[dict] = []
    with startup_span("gaussian.index_jobs", path=str(path), line_count=len(lines)):
        job_ranges = list(_gaussian_job_ranges(lines))
    total_jobs = max(1, len(job_ranges))
    parse_jobs_started = startup_timer()
    for job_index, (start, end) in enumerate(job_ranges, start=1):
        check_parser_cancelled(opts, phase="gaussian_parse_job", path=str(path))
        report_parser_progress(opts, "gaussian_parse_job", current=job_index, total=total_jobs, path=str(path), parser="gaussian", job_index=job_index)
        job_mols, job_meta = _read_gaussian_job_structures(path, lines, job_index, start, end, opts)
        job_metas.append(job_meta)
        all_mols.extend(job_mols)
    startup_duration("gaussian.parse_jobs", parse_jobs_started, path=str(path), job_count=len(job_ranges), molecule_count=len(all_mols))

    if not all_mols:
        raise ValueError("Gaussian log/outから座標ブロックを検出できませんでした。")

    file_metadata_started = startup_timer()
    file_summary = _file_summary(Path(path).name, job_metas)
    file_termination_status = _aggregate_termination_status(job_metas)
    calculation_overview = {
        "source_path": str(path),
        "file_name": Path(path).name,
        "program": "Gaussian",
        "job_count": len(job_metas),
        "termination_status": file_termination_status,
        "termination_status_label": _termination_status_label(file_termination_status),
        "jobs": job_metas,
    }
    for mol in all_mols:
        mol.metadata["file_summary"] = file_summary
        mol.metadata["gaussian_jobs"] = job_metas
        mol.metadata["calculation_overview"] = calculation_overview
        mol.metadata.setdefault("document_kind", "calculation")

    startup_duration("gaussian.shared_metadata", file_metadata_started, path=str(path), job_count=len(job_metas), molecule_count=len(all_mols), scope="file")

    if len(all_mols) == 1:
        all_mols[0].name = Path(path).name
        if not all_mols[0].comment:
            all_mols[0].comment = Path(path).name
    return all_mols

def read_gaussian_log(path: str) -> Molecule:
    return read_gaussian_log_all(path)[-1]
