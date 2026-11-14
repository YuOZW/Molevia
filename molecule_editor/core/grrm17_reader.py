"""Single-file readers for GRRM17 inputs and calculation results."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from molecule_editor.core.bonds import infer_bonds
from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.document_options import DocumentLoadOptions, coerce_load_options
from molecule_editor.core.parser_progress import check_parser_cancelled, report_parser_progress
from molecule_editor.core.grrm17_options import parse_guided_grrm17_options

_JOBS = {"2PSHS", "ADDF", "DS-AFIR", "FREQ", "IRC", "LUP", "MC-AFIR", "MIN", "REENERGY", "REPATH", "RESTRUCT", "SADDLE", "SC-AFIR", "SCW"}


def _is_job(name: str) -> bool:
    return name.upper() in _JOBS or bool(re.fullmatch(r"SC-AFIR(?:[2-9]|10)", name.upper()))
_ELEMENTS = {"H", "HE", "LI", "BE", "B", "C", "N", "O", "F", "NE", "NA", "MG", "AL", "SI", "P", "S", "CL", "AR", "K", "CA", "SC", "TI", "V", "CR", "MN", "FE", "CO", "NI", "CU", "ZN", "GA", "GE", "AS", "SE", "BR", "KR", "RB", "SR", "Y", "ZR", "NB", "MO", "TC", "RU", "RH", "PD", "AG", "CD", "IN", "SN", "SB", "TE", "I", "XE", "CS", "BA", "LA", "CE", "PR", "ND", "PM", "SM", "EU", "GD", "TB", "DY", "HO", "ER", "TM", "YB", "LU", "HF", "TA", "W", "RE", "OS", "IR", "PT", "AU", "HG", "TL", "PB", "BI", "PO", "AT", "RN", "FR", "RA", "AC", "TH", "PA", "U", "NP", "PU", "AM", "CM", "BK", "CF", "ES", "FM", "MD", "NO", "LR", "RF", "DB", "SG", "BH", "HS", "MT", "DS", "RG", "CN", "NH", "FL", "MC", "LV", "TS", "OG"}
_COORD = re.compile(r"^\s*([A-Za-z]{1,2})\s+([-+]?\d*\.?\d+(?:[EeDd][-+]?\d+)?)\s+([-+]?\d*\.?\d+(?:[EeDd][-+]?\d+)?)\s+([-+]?\d*\.?\d+(?:[EeDd][-+]?\d+)?)")
_GEOMETRY = re.compile(r"^\s*#\s*Geometry of\s+(EQ|TS|DC|PT)\s+(\d+)(?:,\s*SYMMETRY\s*=\s*(\S+))?", re.I | re.M)
_APPROX = re.compile(r"^\s*---Approximate\s+(EQ|TS|DC|PT)\s+geometry\s*\(([^)]*)\)", re.I | re.M)
_NODE = re.compile(r"^\s*#\s*NODE\s+(\d+)(?::|;)?\s*(.*)$", re.I)
_ITR = re.compile(r"^\s*#\s*ITR\.?\s*(\d+)", re.I | re.M)
_VALUE = re.compile(r"^\s*(?:ENERGY|Energy)\s*(?:=)?\s*([-+]?\d*\.?\d+(?:[EeDd][-+]?\d+)?)")
_SPIN = re.compile(r"^\s*Spin\(\*\*2\)\s*=\s*([-+]?\d*\.?\d+(?:[EeDd][-+]?\d+)?)", re.I)
_ZPVE = re.compile(r"^\s*ZPVE\s*=\s*([-+]?\d*\.?\d+(?:[EeDd][-+]?\d+)?)", re.I)
_CONNECTION = re.compile(r"^\s*CONNECTION\s*:\s*(.+)$", re.I)


def _prefix(path: Path) -> str:
    with path.open(encoding="utf-8", errors="replace") as handle:
        return handle.read(65536)


def is_grrm17_input(path: str | Path) -> bool:
    try:
        for line in _prefix(Path(path)).splitlines():
            if line.lstrip().startswith("#"):
                name = line.lstrip()[1:].strip().upper().split("/", 1)[0].split(None, 1)[0]
                if _is_job(name):
                    return True
    except OSError:
        pass
    return False


def is_grrm17_output(path: str | Path) -> bool:
    try:
        text = _prefix(Path(path)).lower()
    except OSError:
        return False
    return (
        "global reaction route mapping (grrm) program" in text
        or "update the reaction path by the locally updated planes method" in text
        or "list of equilibrium structures" in text
        or "list of transition structures" in text
        or "list of dissociated structures" in text
        or bool(re.search(r"^\s*#\s*node\s+\d+", text, re.M))
        or bool(re.search(r"^\s*#\s*geometry optimization starting from\b", text, re.M))
        or "list of path top (approximate ts) structures" in text
        or bool(_GEOMETRY.search(text))
        or bool(_APPROX.search(text))
        or bool(_ITR.search(text))
        or bool(re.search(r"^\s*irc(?:irc)+", text, re.M))
    )


def _atom(line: str) -> Atom | None:
    match = _COORD.match(line)
    if not match or match.group(1).upper() not in _ELEMENTS:
        return None
    try:
        return Atom(match.group(1).capitalize(), *(float(value.replace("D", "E").replace("d", "e")) for value in match.groups()[1:]))
    except ValueError:
        return None


def _number(value: str) -> float:
    return float(value.replace("D", "E").replace("d", "e"))


def _atom_numbers(text: str) -> tuple[int, ...]:
    values: list[int] = []
    for token in re.split(r"[\s,]+", text.strip()):
        if not token:
            continue
        match = re.fullmatch(r"(\d+)\s*-\s*(\d+)", token)
        if match:
            values.extend(range(int(match.group(1)), int(match.group(2)) + 1))
        elif token.isdigit():
            values.append(int(token))
    return tuple(values)


def _grrm_input_option_data(option_lines: list[str]) -> dict[str, Any]:
    """Parse supported Options syntax while preserving every original line."""

    data: dict[str, Any] = {"options": option_lines}
    plain: list[str] = []
    index = 0
    while index < len(option_lines):
        line = option_lines[index].strip()
        low = line.casefold()
        if low == "add interaction":
            data["add_interaction_enabled"] = True
            block: list[str] = []
            index += 1
            while index < len(option_lines) and option_lines[index].strip().casefold() != "end":
                block.append(option_lines[index].strip())
                index += 1
            fragments: dict[int, tuple[int, ...]] = {}
            pairs: list[str] = []
            for item in block:
                key, _, value = item.partition("=")
                normalized = key.strip().casefold().replace(" ", "")
                if normalized == "gamma":
                    gamma_parts = value.strip().split()
                    try: data["gamma"] = _number(gamma_parts[0])
                    except ValueError: pass
                    if len(gamma_parts) >= 3 and gamma_parts[1].casefold() == "set":
                        try: data["gamma_set"] = _number(gamma_parts[2])
                        except ValueError: pass
                elif normalized == "target": data["target_atoms"] = _atom_numbers(value)
                elif normalized.startswith("fragm.") and normalized[6:].isdigit(): fragments[int(normalized[6:])] = _atom_numbers(value)
                elif re.fullmatch(r"\d+\s+\d+(?:\s+-)?", item): pairs.append(item)
            if fragments:
                data["interaction_fragments"] = tuple(fragments[index] for index in sorted(fragments))
                data["mc_fragment_1"] = fragments.get(1, ())
                data["mc_fragment_2"] = fragments.get(2, ())
            if pairs: data["interaction_pairs"] = tuple(pairs)
            index += 1
            continue
        if low == "gauinpb":
            block = []
            index += 1
            while index < len(option_lines) and option_lines[index].strip().casefold() != "end":
                block.append(option_lines[index].rstrip())
                index += 1
            data["gaussian_input_bottom"] = tuple(block)
            index += 1
            continue
        key, separator, value = line.partition("=")
        normalized = key.strip().casefold().replace(" ", "")
        value = value.strip() if separator else ""
        try:
            if normalized == "nfault": data["n_fault"] = int(value)
            elif normalized == "nsample": data["n_sample"] = int(value)
            elif normalized == "maxpath": data["max_path"] = int(value)
            elif normalized == "gaumem": data["gau_memory_mw"] = int(value)
            elif normalized == "gauproc": data["gau_processors"] = int(value)
            elif low == "sc=findudc": data["sc_find_udc"] = True
            elif low == "nobondrearrange": data["no_bond_rearrange"] = True
            else: plain.append(line)
        except ValueError:
            plain.append(line)
        index += 1
    guided, raw = parse_guided_grrm17_options(plain)
    data["guided_options"] = guided
    data["extra_options"] = raw
    return data


def read_grrm17_input(path: str, options: DocumentLoadOptions | None = None) -> Molecule:
    opts = coerce_load_options(options)
    file_path, lines = Path(path), Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    route_index = next((i for i, line in enumerate(lines) if line.lstrip().startswith("#")), -1)
    route_text = lines[route_index].lstrip()[1:].strip() if route_index >= 0 else "GRRM17"
    route = route_text.split("/", 2)
    job, method = route[0].upper(), route[1] if len(route) > 1 else ""
    level_tail = route[2].strip() if len(route) > 2 else ""
    basis, _, route_suffix = level_tail.partition(" ")
    directives = {key.strip().lower(): value.strip() for line in lines[:max(route_index, 0)] if line.strip().startswith("%") and "=" in line for key, value in [line.strip()[1:].split("=", 1)]}
    charge = multiplicity = None
    start = -1
    for i, line in enumerate(lines[route_index + 1:], route_index + 1):
        values = line.split()
        if len(values) == 2:
            try:
                charge, multiplicity, start = int(values[0]), int(values[1]), i
                break
            except ValueError:
                continue
    atoms, external, frozen, product, reactant, option_lines, section = [], [], [], [], [], [], "coordinates"
    external_atoms: tuple[int, ...] = ()
    frozen_atoms: tuple[int, ...] = ()
    for i, line in enumerate(lines[start + 1:], start + 1):
        if i % 1000 == 0:
            check_parser_cancelled(opts, phase="grrm17_input", path=str(file_path)); report_parser_progress(opts, "grrm17_input", current=i, total=len(lines), path=str(file_path), parser="grrm17")
        word = line.strip().lower()
        if word == "product": section = "product"; continue
        if word == "reactant": section = "reactant"; continue
        if word == "external atoms": section = "external"; continue
        if word == "frozen atoms": section = "frozen"; continue
        if word == "options": section = "options"; continue
        if section == "options":
            if line.strip(): option_lines.append(line.strip())
            continue
        role_match = re.match(r"^\s*(External|Frozen)\s+Atoms\s*=\s*(.+)$", line, re.I)
        if role_match and section == "coordinates":
            if role_match.group(1).casefold() == "external": external_atoms = _atom_numbers(role_match.group(2))
            else: frozen_atoms = _atom_numbers(role_match.group(2))
            continue
        atom = _atom(line)
        if atom:
            if section == "coordinates": atoms.append(atom)
            elif section == "external": external.append(atom)
            elif section == "frozen": frozen.append(atom)
            elif section == "product": product.append(atom)
            elif section == "reactant": reactant.append(atom)
    if external:
        external_atoms = tuple(range(len(atoms) + 1, len(atoms) + len(external) + 1))
    if frozen:
        frozen_atoms = tuple(range(len(atoms) + len(external) + 1, len(atoms) + len(external) + len(frozen) + 1))
    atoms.extend(external)
    atoms.extend(frozen)
    option_data = _grrm_input_option_data(option_lines)
    option_data.update({"job_type": job, "method": method, "basis": basis, "route_suffix": route_suffix.strip(), "route_text": route_text, "charge": charge, "multiplicity": multiplicity, "infile": directives.get("infile", ""), "external_link": directives.get("link", ""), "external_atoms": external_atoms, "frozen_atoms": frozen_atoms, "product_coordinates": [(a.symbol, a.x, a.y, a.z) for a in product], "reactant_coordinates": [(a.symbol, a.x, a.y, a.z) for a in reactant], "verbatim_options": tuple(option_lines)})
    # MC part numbers are the optional fifth coordinate-column value.
    if job == "MC-AFIR":
        part_values = []
        for line in lines[start + 1:]:
            if line.strip().casefold() in {"reactant", "options"}: break
            fields = line.split()
            if _atom(line) and len(fields) >= 5:
                try: part_values.append(int(fields[4]))
                except ValueError: pass
        option_data["mc_part_numbers"] = tuple(part_values)
    mol = Molecule(name=file_path.name, path=str(file_path), atoms=atoms, source_format="grrm17_input", comment=f"GRRM17 {job} input", metadata={"input_program_id": "grrm17", "grrm17_input": option_data})
    if atoms: infer_bonds(mol)
    return mol


def _make_molecule(path: Path, record: dict[str, Any], summary: dict[str, Any]) -> Molecule:
    kind, number = record["kind"], record["number"]
    data = {"job_type": summary["job_type"], "record_kind": kind, "record_index": number, "label": f"{kind} {number}", "symmetry": record.get("symmetry", ""), "energy_hartree": record.get("energy_hartree"), "spin_square": record.get("spin_square"), "zpve_hartree": record.get("zpve_hartree"), "connection": record.get("connection", ""), "normal_termination": summary["normal_termination"]}
    metadata: dict[str, Any] = {"program_id": "grrm17", "grrm17": data}
    for key in ("energy_hartree", "spin_square", "zpve_hartree"):
        if data[key] is not None: metadata[key] = data[key]
    if kind == "Iteration": metadata["optimization_step"] = number
    mol = Molecule(name=f"{path.stem}: {data['label']}", path=str(path), atoms=record["atoms"], source_format="grrm17_log", comment=f"GRRM17 {data['label']}", metadata=metadata, read_only=True)
    annotate_document_kind(mol, DocumentKind.CALCULATION)
    return mol


def read_grrm17_log_all(path: str, options: DocumentLoadOptions | None = None) -> list[Molecule]:
    opts, file_path = coerce_load_options(options), Path(path)
    summary: dict[str, Any] = {"job_type": "GRRM17", "normal_termination": False}
    records: list[dict[str, Any]] = []; current: dict[str, Any] | None = None
    with file_path.open(encoding="utf-8", errors="replace") as handle:
        for line_number, line in enumerate(handle, 1):
            if line_number % 1000 == 0:
                check_parser_cancelled(opts, phase="grrm17_log", path=str(file_path)); report_parser_progress(opts, "grrm17_log", current=line_number, path=str(file_path), parser="grrm17")
            low = line.lower()
            if "normal termination" in low: summary["normal_termination"] = True
            route = re.match(r"^\s*#\s*([A-Za-z][A-Za-z0-9-]*)\b", line)
            if route and _is_job(route.group(1)): summary["job_type"] = route.group(1).upper()
            geo, approx, node, itr = _GEOMETRY.match(line), _APPROX.match(line), _NODE.match(line), _ITR.match(line)
            if geo or approx or node or itr:
                if current and current["atoms"]: records.append(current)
                if geo: current = {"kind": geo.group(1).upper(), "number": int(geo.group(2)), "atoms": [], "symmetry": geo.group(3) or "", "coordinates_closed": False}
                elif approx:
                    number_match = re.search(r"\d+", approx.group(2))
                    current = {"kind": approx.group(1).upper(), "number": int(number_match.group()) if number_match else len(records), "atoms": [], "coordinates_closed": False}
                elif node:
                    current = {"kind": "LUP node", "number": int(node.group(1)), "atoms": [], "coordinates_closed": False}
                    energy = _VALUE.match(node.group(2))
                    if energy: current["energy_hartree"] = _number(energy.group(1))
                else: current = {"kind": "Iteration", "number": int(itr.group(1)), "atoms": [], "coordinates_closed": False}
                continue
            if not current: continue
            atom = _atom(line)
            if atom is not None:
                if not current["coordinates_closed"]:
                    current["atoms"].append(atom)
                continue
            # A GRRM coordinate block is contiguous.  Later coordinate-looking
            # lines belong to a subsequent report (for example an "Optimized
            # structure" printed after an iteration) and must never be merged
            # into the selected record.
            if current["atoms"]:
                current["coordinates_closed"] = True
            for pattern, key in ((_VALUE, "energy_hartree"), (_SPIN, "spin_square"), (_ZPVE, "zpve_hartree")):
                found = pattern.match(line)
                if found: current[key] = _number(found.group(1)); break
            connection = _CONNECTION.match(line)
            if connection: current["connection"] = connection.group(1).strip()
    if current and current["atoms"]: records.append(current)
    molecules = [_make_molecule(file_path, record, summary) for record in records]
    if not molecules:
        placeholder = Molecule(name=file_path.name, path=str(file_path), atoms=[], source_format="grrm17_log", comment="GRRM17 result summary (no geometry in this file)", metadata={"program_id": "grrm17", "grrm17": {**summary, "record_kind": "summary", "label": "Summary"}}, read_only=True)
        annotate_document_kind(placeholder, DocumentKind.CALCULATION)
        return [placeholder]
    for index, mol in enumerate(molecules):
        mol.metadata.update({
            "frame_index": index,
            "frame_count": len(molecules),
            "bond_connectivity_inferred_per_structure": True,
            # GRRM coordinates do not carry bond orders.  Applying the generic
            # graph-based order estimator to every path node is prohibitively
            # expensive and does not make the distance-derived connectivity
            # more accurate.
            "skip_auto_bond_order_inference": "grrm17_per_structure_connectivity",
        })
        infer_bonds(mol)
    return molecules
