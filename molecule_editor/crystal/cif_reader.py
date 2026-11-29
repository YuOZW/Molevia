from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from hashlib import file_digest
from pathlib import Path
from molecule_editor.core.document_options import DocumentLoadOptions, coerce_load_options
from molecule_editor.core.parser_progress import check_parser_cancelled, report_parser_progress
from typing import Any, Dict, Iterable, List, Optional, Tuple

import numpy as np

from molecule_editor.crystal.models import (
    CifReadWarning,
    CrystalBondRecord,
    CrystalHydrogenBondRecord,
    CrystalSite,
    CrystalStructure,
    UnitCell,
)
from molecule_editor.crystal.spacegroup_symmetry import parse_cif_symmetry_reference, resolve_space_group_symmetry
from molecule_editor.crystal.adp import tensor_from_components, summarize_adps
from molecule_editor.crystal.cif_validation import validate_crystal_structure as validate_cif_structure, warning_dicts
from molecule_editor.crystal.disorder import summarize_disorder
from molecule_editor.core.performance import perf_event, perf_span
from molecule_editor.core.startup_trace import startup_duration, startup_span, startup_timer

_ATOMIC_SYMBOLS = {
    "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne", "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar",
    "K", "Ca", "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Ga", "Ge", "As", "Se", "Br", "Kr",
    "Rb", "Sr", "Y", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn", "Sb", "Te", "I", "Xe",
    "Cs", "Ba", "La", "Ce", "Pr", "Nd", "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb", "Lu", "Hf",
    "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg", "Tl", "Pb", "Bi", "Po", "At", "Rn",
}

NULL_VALUES = {"", ".", "?", "'?'", "'.'", '"?"', '"."'}

CELL_A_TAGS = ("_cell_length_a",)
CELL_B_TAGS = ("_cell_length_b",)
CELL_C_TAGS = ("_cell_length_c",)
CELL_ALPHA_TAGS = ("_cell_angle_alpha",)
CELL_BETA_TAGS = ("_cell_angle_beta",)
CELL_GAMMA_TAGS = ("_cell_angle_gamma",)

ATOM_LABEL_TAGS = ("_atom_site_label", "_atom_site_label_alt_id")
ATOM_SYMBOL_TAGS = ("_atom_site_type_symbol", "_atom_site_label")
ATOM_FRAC_X_TAGS = ("_atom_site_fract_x",)
ATOM_FRAC_Y_TAGS = ("_atom_site_fract_y",)
ATOM_FRAC_Z_TAGS = ("_atom_site_fract_z",)
ATOM_CART_X_TAGS = ("_atom_site_Cartn_x", "_atom_site_cartn_x")
ATOM_CART_Y_TAGS = ("_atom_site_Cartn_y", "_atom_site_cartn_y")
ATOM_CART_Z_TAGS = ("_atom_site_Cartn_z", "_atom_site_cartn_z")
ATOM_FRAC_TAGS = (ATOM_FRAC_X_TAGS, ATOM_FRAC_Y_TAGS, ATOM_FRAC_Z_TAGS)
ATOM_CART_TAGS = (ATOM_CART_X_TAGS, ATOM_CART_Y_TAGS, ATOM_CART_Z_TAGS)


def _normalized_symbol(raw: str) -> str:
    s = str(raw).strip().strip("'\"")
    if not s or s in {".", "?"}:
        return "X"
    m = re.search(r"[A-Za-z]{1,2}", s)
    token = m.group(0) if m else s
    token = token[0].upper() + token[1:].lower()
    if token in _ATOMIC_SYMBOLS:
        return token
    token = token[0].upper()
    return token if token in _ATOMIC_SYMBOLS else token


def _strip_uncertainty(value: Any, default: float = 0.0) -> float:
    s = str(value if value is not None else "").strip().strip("'\"")
    if s in NULL_VALUES:
        return default
    # 12.345(6) -> 12.345, 1.23(4)e-2 -> 1.23e-2
    s = re.sub(r"(?<=\d)\([0-9]+\)(?=($|[eE][+-]?\d+$))", "", s)
    try:
        return float(s)
    except Exception:
        return default



@dataclass
class _CifParsedDocument:
    """One physical CIF parse shared by loader detection and block readers.

    Gemmi keeps the parsed document in its compact native representation.  We
    extract only block names and lightweight metadata during initial file open;
    full scalar/loop Python payloads are created only for a selected block.
    The fallback parser has no equivalent native document, so its already
    materialized blocks are retained for compatibility.
    """

    path: str
    loader: str
    gemmi_document: Any | None = None
    fallback_blocks: Optional[List[Tuple[str, Dict[str, str], List[Tuple[List[str], List[List[str]]]]]]] = None

    @property
    def block_count(self) -> int:
        if self.loader == "gemmi" and self.gemmi_document is not None:
            return int(len(self.gemmi_document))
        return len(self.fallback_blocks or [])

    def block_name(self, zero_based_index: int) -> str:
        if self.loader == "gemmi" and self.gemmi_document is not None:
            block = self.gemmi_document[int(zero_based_index)]
            return str(getattr(block, "name", "") or Path(self.path).stem)
        blocks = self.fallback_blocks or []
        return str(blocks[int(zero_based_index)][0] or Path(self.path).stem)

    def block_metadata(self, zero_based_index: int) -> Dict[str, Any]:
        if self.loader == "gemmi" and self.gemmi_document is not None:
            return _cif_block_metadata_from_gemmi(self.gemmi_document[int(zero_based_index)])
        name, scalars, loops = (self.fallback_blocks or [])[int(zero_based_index)]
        return _cif_block_metadata(name, scalars, loops)

    def materialize_block(
        self, zero_based_index: int
    ) -> Tuple[str, Dict[str, str], List[Tuple[List[str], List[List[str]]]]]:
        if self.loader == "gemmi" and self.gemmi_document is not None:
            with startup_span(
                "cif.materialize_block_payload",
                path=str(self.path),
                block_index=int(zero_based_index) + 1,
                loader="gemmi",
            ):
                return _gemmi_block_to_parsed(self.gemmi_document[int(zero_based_index)], self.path)
        return (self.fallback_blocks or [])[int(zero_based_index)]


@dataclass
class CifLazyBlockRef:
    """Metadata-first CIF block reference with on-demand payload conversion.

    For Gemmi-backed files, ``scalars`` and ``loops`` remain ``None`` until the
    block is selected.  This avoids converting every value in every data block
    into Python strings/lists during initial file open.  Fallback-parser blocks
    remain eagerly materialized because that parser already operates on Python
    text structures.
    """

    path: str
    data_name: str
    scalars: Optional[Dict[str, str]] = None
    loops: Optional[List[Tuple[List[str], List[List[str]]]]] = None
    loader: str = "fallback"
    block_index: int = 1
    block_count: int = 1
    metadata: Dict[str, Any] = field(default_factory=dict)
    _document: Optional[_CifParsedDocument] = field(default=None, repr=False)
    _crystal: Optional[CrystalStructure] = field(default=None, init=False, repr=False)

    @property
    def atom_count(self) -> int:
        return int(self.metadata.get("atom_count") or 0)

    @property
    def structural(self) -> bool:
        return bool(self.metadata.get("has_atom_sites")) and self.atom_count > 0

    @property
    def payload_materialized(self) -> bool:
        return self.scalars is not None and self.loops is not None

    def _materialize_payload(self) -> Tuple[Dict[str, str], List[Tuple[List[str], List[List[str]]]]]:
        if not self.payload_materialized:
            if self._document is None:
                raise RuntimeError(f"CIF data block payload is unavailable: {self.data_name}")
            data_name, scalars, loops = self._document.materialize_block(int(self.block_index) - 1)
            self.data_name = str(data_name or self.data_name)
            self.scalars = scalars
            self.loops = loops
            self.metadata["cif_block_payload_materialized"] = True
            perf_event(
                "core.cif.lazy_block.payload_materialized",
                path=str(self.path),
                data_name=str(self.data_name or ""),
                block_index=int(self.block_index),
                loader=str(self.loader),
            )
        return self.scalars or {}, self.loops or []

    def build_crystal(self) -> CrystalStructure:
        if self._crystal is None:
            scalars, loops = self._materialize_payload()
            with perf_span(
                "core.cif.lazy_block.build_crystal",
                path=str(self.path),
                data_name=str(self.data_name or ""),
                block_index=int(self.block_index),
                cached=False,
            ):
                crystal = _crystal_from_parsed(self.path, self.data_name, scalars, loops, loader=self.loader)
            crystal.metadata["data_block_index"] = int(self.block_index)
            crystal.metadata["data_block_count"] = int(self.block_count)
            if "cif_source_sha256" in self.metadata:
                crystal.metadata["cif_source_sha256"] = self.metadata["cif_source_sha256"]
            crystal.metadata["cif_lazy_block_built"] = True
            crystal.metadata["cif_lazy_block_cache_hit"] = False
            self._crystal = crystal
        else:
            perf_event(
                "core.cif.lazy_block.cache_hit",
                path=str(self.path),
                data_name=str(self.data_name or ""),
                block_index=int(self.block_index),
            )
            try:
                self._crystal.metadata["cif_lazy_block_cache_hit"] = True
            except Exception:
                pass
        return self._crystal


def _cif_loop_row_count(loops: List[Tuple[List[str], List[List[str]]]], required_any: Iterable[str]) -> int:
    headers, rows = _find_loop(loops, required_any)
    return len(rows) if headers else 0


def _cif_block_metadata(data_name: str, scalars: Dict[str, str], loops: List[Tuple[List[str], List[List[str]]]]) -> Dict[str, Any]:
    atom_count = _cif_loop_row_count(loops, ("_atom_site_label", "_atom_site_type_symbol", "_atom_site_fract_x", "_atom_site_Cartn_x"))
    sym_count = _cif_loop_row_count(loops, ("_space_group_symop_operation_xyz", "_symmetry_equiv_pos_as_xyz"))
    geom_bond_count = _cif_loop_row_count(loops, ("_geom_bond_atom_site_label_1", "_geom_bond_atom_site_label_2"))
    geom_hbond_count = _cif_loop_row_count(loops, ("_geom_hbond_atom_site_label_D", "_geom_hbond_atom_site_A", "_geom_hbond_atom_site_label_A"))
    sg_number_raw = _get_first(scalars, ("_space_group_IT_number", "_symmetry_Int_Tables_number"), "")
    try:
        sg_number = int(float(sg_number_raw)) if str(sg_number_raw).strip() not in {"", ".", "?"} else None
    except Exception:
        sg_number = None
    return {
        "data_block": data_name,
        "formula_sum": _get_first(scalars, ("_chemical_formula_sum",), ""),
        "formula_moiety": _get_first(scalars, ("_chemical_formula_moiety",), ""),
        "cell_formula_units_Z": _get_first(scalars, ("_cell_formula_units_Z",), ""),
        "density": _get_first(scalars, ("_exptl_crystal_density_diffrn",), ""),
        "r_factor": _get_first(scalars, ("_refine_ls_R_factor_gt", "_refine_ls_R_factor_all"), ""),
        "wR_factor": _get_first(scalars, ("_refine_ls_wR_factor_ref",), ""),
        "theta_max": _get_first(scalars, ("_diffrn_reflns_theta_max",), ""),
        "space_group_name": _clean_value(_get_first(scalars, ("_space_group_name_H-M_alt", "_symmetry_space_group_name_H-M", "_space_group_name_Hall"), "")) or None,
        "space_group_number": sg_number,
        "cell": {
            "a": _strip_uncertainty(_get_first(scalars, CELL_A_TAGS, 1.0), 1.0),
            "b": _strip_uncertainty(_get_first(scalars, CELL_B_TAGS, 1.0), 1.0),
            "c": _strip_uncertainty(_get_first(scalars, CELL_C_TAGS, 1.0), 1.0),
            "alpha": _strip_uncertainty(_get_first(scalars, CELL_ALPHA_TAGS, 90.0), 90.0),
            "beta": _strip_uncertainty(_get_first(scalars, CELL_BETA_TAGS, 90.0), 90.0),
            "gamma": _strip_uncertainty(_get_first(scalars, CELL_GAMMA_TAGS, 90.0), 90.0),
        },
        "atom_count": int(atom_count),
        "symmetry_operation_count": int(sym_count),
        "geom_bond_count": int(geom_bond_count),
        "geom_hbond_count": int(geom_hbond_count),
        "loop_count": len(loops),
        "has_atom_sites": atom_count > 0,
    }


def _gemmi_find_first_value(block: Any, names: Iterable[str], default: Any = "") -> Any:
    for name in names:
        try:
            value = block.find_value(str(name))
        except Exception:
            value = None
        if value is not None and _clean_value(value) not in {"", ".", "?"}:
            return _gemmi_value_to_str(value)
    return default


def _gemmi_loop_row_count(block: Any, names: Iterable[str]) -> int:
    for name in names:
        try:
            column = block.find_loop(str(name))
        except Exception:
            column = None
        if column is not None:
            try:
                count = int(len(column))
            except Exception:
                count = 0
            if count > 0:
                return count
    return 0


def _gemmi_loop_count(block: Any) -> int:
    count = 0
    try:
        items = block
    except Exception:
        return 0
    for item in items:
        try:
            loop = item.loop
        except Exception:
            loop = None
        if loop is not None:
            count += 1
    return count


def _cif_block_metadata_from_gemmi(block: Any) -> Dict[str, Any]:
    """Extract tree/selection metadata without converting complete loop payloads."""

    atom_count = _gemmi_loop_row_count(
        block,
        ("_atom_site_label", "_atom_site_type_symbol", "_atom_site_fract_x", "_atom_site_Cartn_x"),
    )
    sym_count = _gemmi_loop_row_count(
        block, ("_space_group_symop_operation_xyz", "_symmetry_equiv_pos_as_xyz")
    )
    geom_bond_count = _gemmi_loop_row_count(
        block, ("_geom_bond_atom_site_label_1", "_geom_bond_atom_site_label_2")
    )
    geom_hbond_count = _gemmi_loop_row_count(
        block,
        ("_geom_hbond_atom_site_label_D", "_geom_hbond_atom_site_A", "_geom_hbond_atom_site_label_A"),
    )
    sg_number_raw = _gemmi_find_first_value(
        block, ("_space_group_IT_number", "_symmetry_Int_Tables_number"), ""
    )
    try:
        sg_number = int(float(sg_number_raw)) if str(sg_number_raw).strip() not in {"", ".", "?"} else None
    except Exception:
        sg_number = None
    data_name = str(getattr(block, "name", "") or "")
    return {
        "data_block": data_name,
        "formula_sum": _gemmi_find_first_value(block, ("_chemical_formula_sum",), ""),
        "formula_moiety": _gemmi_find_first_value(block, ("_chemical_formula_moiety",), ""),
        "cell_formula_units_Z": _gemmi_find_first_value(block, ("_cell_formula_units_Z",), ""),
        "density": _gemmi_find_first_value(block, ("_exptl_crystal_density_diffrn",), ""),
        "r_factor": _gemmi_find_first_value(
            block, ("_refine_ls_R_factor_gt", "_refine_ls_R_factor_all"), ""
        ),
        "wR_factor": _gemmi_find_first_value(block, ("_refine_ls_wR_factor_ref",), ""),
        "theta_max": _gemmi_find_first_value(block, ("_diffrn_reflns_theta_max",), ""),
        "space_group_name": _clean_value(
            _gemmi_find_first_value(
                block,
                ("_space_group_name_H-M_alt", "_symmetry_space_group_name_H-M", "_space_group_name_Hall"),
                "",
            )
        )
        or None,
        "space_group_number": sg_number,
        "cell": {
            "a": _strip_uncertainty(_gemmi_find_first_value(block, CELL_A_TAGS, 1.0), 1.0),
            "b": _strip_uncertainty(_gemmi_find_first_value(block, CELL_B_TAGS, 1.0), 1.0),
            "c": _strip_uncertainty(_gemmi_find_first_value(block, CELL_C_TAGS, 1.0), 1.0),
            "alpha": _strip_uncertainty(_gemmi_find_first_value(block, CELL_ALPHA_TAGS, 90.0), 90.0),
            "beta": _strip_uncertainty(_gemmi_find_first_value(block, CELL_BETA_TAGS, 90.0), 90.0),
            "gamma": _strip_uncertainty(_gemmi_find_first_value(block, CELL_GAMMA_TAGS, 90.0), 90.0),
        },
        "atom_count": int(atom_count),
        "symmetry_operation_count": int(sym_count),
        "geom_bond_count": int(geom_bond_count),
        "geom_hbond_count": int(geom_hbond_count),
        "loop_count": _gemmi_loop_count(block),
        "has_atom_sites": atom_count > 0,
        "cif_block_payload_materialized": False,
    }


def _source_fingerprint(path: Path) -> tuple[int, int, int, int, int]:
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def read_cif_block_refs(path: str, options: DocumentLoadOptions | None = None) -> List[CifLazyBlockRef]:
    """Read one CIF document and return metadata-first lazy block refs."""
    opts = coerce_load_options(options)
    with perf_span("core.cif.read_cif_block_refs", path=str(path)):
        with startup_span("cif.detect_loader", path=str(path)):
            preferred_loader = _block_loader_name(path)
        report_parser_progress(opts, "cif_parse_blocks_start", current=0, total=1, path=str(path), parser="cif")
        check_parser_cancelled(opts, phase="cif_parse_blocks_start", path=str(path))
        with startup_span("cif.parse_blocks", path=str(path), preferred_loader=str(preferred_loader)):
            source = Path(path)
            fingerprint = _source_fingerprint(source)
            document = _load_cif_document(path, preferred_loader=preferred_loader)
            with source.open("rb") as stream:
                source_sha256 = file_digest(stream, "sha256").hexdigest()
            if _source_fingerprint(source) != fingerprint:
                raise ValueError("読み込み中にCIFファイルが変更されました。最新のファイルを開き直してください。")
        total_blocks = document.block_count
        report_parser_progress(
            opts,
            "cif_parse_blocks_done",
            current=total_blocks,
            total=max(1, total_blocks),
            path=str(path),
            parser="cif",
            block_count=total_blocks,
            loader=document.loader,
        )
        refs: List[CifLazyBlockRef] = []
        for zero_index in range(total_blocks):
            block_index = zero_index + 1
            data_name = document.block_name(zero_index)
            check_parser_cancelled(opts, phase="cif_block_metadata", path=str(path))
            report_parser_progress(
                opts,
                "cif_block_metadata",
                current=block_index,
                total=max(1, total_blocks),
                path=str(path),
                parser="cif",
                block_index=block_index,
                data_name=data_name,
            )
            metadata_started = startup_timer()
            metadata = document.block_metadata(zero_index)
            metadata["cif_source_sha256"] = source_sha256
            startup_duration(
                "cif.block_metadata",
                metadata_started,
                path=str(path),
                data_name=str(data_name or ""),
                block_index=block_index,
                payload_materialized=document.loader != "gemmi",
            )
            if document.loader == "fallback":
                _fallback_name, scalars, loops = document.materialize_block(zero_index)
                metadata["cif_block_payload_materialized"] = True
            else:
                scalars = None
                loops = None
            refs.append(
                CifLazyBlockRef(
                    path=str(path),
                    data_name=data_name,
                    scalars=scalars,
                    loops=loops,
                    loader=document.loader,
                    block_index=block_index,
                    block_count=total_blocks,
                    metadata=metadata,
                    _document=document,
                )
            )
        perf_event(
            "core.cif.read_cif_block_refs.loaded",
            path=str(path),
            block_count=len(refs),
            loader=document.loader,
            gemmi_read_count=1 if document.loader == "gemmi" else 0,
            lazy_payload_count=sum(1 for ref in refs if not ref.payload_materialized),
        )
        return refs


def _clean_value(value: Any) -> str:
    s = str(value if value is not None else "").strip()
    if len(s) >= 2 and ((s[0] == s[-1] == "'") or (s[0] == s[-1] == '"')):
        s = s[1:-1]
    return s


def _is_nullish(value: Any) -> bool:
    return _clean_value(value) in {"", ".", "?"}


def _optional_text(value: Any) -> str | None:
    return None if _is_nullish(value) else _clean_value(value)


def _tokenize_line(line: str) -> List[str]:
    try:
        lexer = shlex.shlex(line, posix=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        return list(lexer)
    except Exception:
        return line.split()


def _preprocess_cif_text(text: str) -> List[str]:
    """Return logical lines, preserving semicolon-delimited text blocks as tokens."""
    raw_lines = text.splitlines()
    out: List[str] = []
    i = 0
    while i < len(raw_lines):
        line = raw_lines[i].rstrip("\n")
        if line.startswith(";"):
            block: List[str] = []
            i += 1
            while i < len(raw_lines) and not raw_lines[i].startswith(";"):
                block.append(raw_lines[i].rstrip("\n"))
                i += 1
            out.append("'" + "\\n".join(block).replace("'", "") + "'")
            if i < len(raw_lines):
                i += 1
            continue
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            out.append(stripped)
        i += 1
    return out


def _parse_cif_lines(lines: List[str], default_name: str) -> Tuple[str, Dict[str, str], List[Tuple[List[str], List[List[str]]]]]:
    data_name = default_name
    scalars: Dict[str, str] = {}
    loops: List[Tuple[List[str], List[List[str]]]] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        lower = line.lower()
        if lower.startswith("data_"):
            data_name = line[5:].strip() or data_name
            i += 1
            continue
        if lower == "loop_":
            i += 1
            headers: List[str] = []
            while i < len(lines) and lines[i].startswith("_"):
                headers.append(lines[i].split()[0])
                i += 1
            rows: List[List[str]] = []
            tokens: List[str] = []
            while i < len(lines):
                nxt = lines[i]
                nxt_lower = nxt.lower()
                if nxt_lower == "loop_" or nxt_lower.startswith("data_") or nxt.startswith("_"):
                    break
                tokens.extend(_tokenize_line(nxt))
                i += 1
            n = len(headers)
            if n > 0:
                for k in range(0, len(tokens), n):
                    row = tokens[k:k + n]
                    if len(row) == n:
                        rows.append(row)
            loops.append((headers, rows))
            continue
        if line.startswith("_"):
            parts = _tokenize_line(line)
            key = parts[0]
            if len(parts) >= 2:
                scalars[key] = _clean_value(" ".join(parts[1:]))
                i += 1
                continue
            if i + 1 < len(lines):
                scalars[key] = _clean_value(lines[i + 1])
                i += 2
                continue
        i += 1
    return data_name, scalars, loops


def _split_cif_blocks(path: str) -> List[Tuple[str, List[str]]]:
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    lines = _preprocess_cif_text(text)
    default_name = Path(path).stem
    blocks: List[Tuple[str, List[str]]] = []
    header: List[str] = []
    current: List[str] = []
    current_name = default_name
    seen_data = False
    for line in lines:
        if line.lower().startswith("data_"):
            if current:
                blocks.append((current_name, header + current))
            current_name = line[5:].strip() or default_name
            current = [line]
            seen_data = True
            continue
        if seen_data:
            current.append(line)
        else:
            header.append(line)
    if current:
        blocks.append((current_name, header + current))
    if not blocks:
        blocks.append((default_name, header))
    return blocks


def _gemmi_value_to_str(value: Any) -> str:
    # Gemmi's as_string returns an empty string for both CIF null markers.
    if value in ("?", "."):
        return value
    try:
        import gemmi  # type: ignore
        converted = gemmi.cif.as_string(value)
        if converted is not None:
            return _clean_value(converted)
    except Exception:
        pass
    return _clean_value(value)


def _gemmi_block_to_parsed(
    block: Any, path: str
) -> Tuple[str, Dict[str, str], List[Tuple[List[str], List[List[str]]]]]:
    """Convert one Gemmi block to the legacy Python scalar/loop payload."""

    scalars: Dict[str, str] = {}
    loops: List[Tuple[List[str], List[List[str]]]] = []
    for item in block:
        try:
            pair = item.pair
        except Exception:
            pair = None
        if pair:
            key, value = pair
            scalars[str(key)] = _gemmi_value_to_str(value)
            continue
        try:
            loop = item.loop
        except Exception:
            loop = None
        if loop is not None:
            headers = [str(t) for t in loop.tags]
            width = int(loop.width())
            values = [_gemmi_value_to_str(v) for v in list(loop.values)]
            rows: List[List[str]] = []
            if width > 0:
                for i in range(0, len(values), width):
                    row = values[i:i + width]
                    if len(row) == width:
                        rows.append(row)
            loops.append((headers, rows))
    return str(getattr(block, "name", "") or Path(path).stem), scalars, loops


def _read_gemmi_document(path: str) -> Any:
    import_started = startup_timer()
    import gemmi  # type: ignore
    startup_duration("cif.import_gemmi", import_started, path=str(path))

    with startup_span("cif.gemmi_read_file", path=str(path)):
        with perf_span("core.cif.parse.gemmi_read_file", path=str(path)):
            return gemmi.cif.read_file(str(path))


def _load_cif_document(path: str, *, preferred_loader: str | None = None) -> _CifParsedDocument:
    """Parse a CIF once and retain the parse result for all block operations."""

    preferred = str(preferred_loader or _block_loader_name(path))
    if preferred == "gemmi":
        try:
            doc = _read_gemmi_document(path)
            if len(doc) > 0:
                perf_event(
                    "core.cif.parse_blocks.loaded",
                    path=str(path),
                    loader="gemmi",
                    block_count=len(doc),
                    gemmi_read_count=1,
                )
                return _CifParsedDocument(path=str(path), loader="gemmi", gemmi_document=doc)
        except Exception as exc:
            perf_event(
                "core.cif.parse.gemmi_failed",
                path=str(path),
                exception_type=type(exc).__name__,
                exception_message=str(exc),
            )
    fallback = [_parse_cif_lines(lines, default_name) for default_name, lines in _split_cif_blocks(path)]
    perf_event(
        "core.cif.parse_blocks.loaded",
        path=str(path),
        loader="fallback",
        block_count=len(fallback),
        gemmi_read_count=1 if preferred == "gemmi" else 0,
    )
    return _CifParsedDocument(path=str(path), loader="fallback", fallback_blocks=fallback)


def _parse_cif_blocks_with_gemmi(
    path: str, *, document: Any | None = None
) -> List[Tuple[str, Dict[str, str], List[Tuple[List[str], List[List[str]]]]]]:
    """Compatibility helper that converts all blocks from one Gemmi document."""

    doc = document if document is not None else _read_gemmi_document(path)
    return [_gemmi_block_to_parsed(block, path) for block in doc]


def parse_cif_loops_and_scalars(path: str) -> Tuple[str, Dict[str, str], List[Tuple[List[str], List[List[str]]]]]:
    errors: List[str] = []
    for parsed in parse_cif_blocks(path):
        try:
            _crystal_from_parsed(path, *parsed)
            return parsed
        except Exception as exc:
            errors.append(f"{parsed[0]}: {exc}")
            continue
    if errors:
        raise ValueError("CIFから読み込み可能なdata blockを検出できませんでした.\n" + "\n".join(errors[:5]))
    return _parse_cif_lines(_split_cif_blocks(path)[0][1], Path(path).stem)


def parse_cif_blocks(path: str) -> List[Tuple[str, Dict[str, str], List[Tuple[List[str], List[List[str]]]]]]:
    """Return fully materialized blocks while parsing the physical file once."""

    with perf_span("core.cif.parse_blocks", path=str(path)):
        document = _load_cif_document(path, preferred_loader=_block_loader_name(path))
        return [document.materialize_block(index) for index in range(document.block_count)]


def _lower_key_map(mapping: Dict[str, str]) -> Dict[str, str]:
    return {str(k).lower(): str(k) for k in mapping.keys()}


def _find_key(mapping: Dict[str, str], names: Iterable[str]) -> Optional[str]:
    lower = _lower_key_map(mapping)
    for name in names:
        key = lower.get(str(name).lower())
        if key is not None:
            return key
    return None


def _find_loop(loops: Iterable[Tuple[List[str], List[List[str]]]], required_any: Iterable[str]) -> Tuple[List[str], List[List[str]]]:
    keys = {str(k).lower() for k in required_any}
    for headers, rows in loops:
        h = {str(x).lower() for x in headers}
        if h & keys:
            return headers, rows
    return [], []


def _loop_records(headers: List[str], rows: List[List[str]]) -> List[Dict[str, str]]:
    return [{headers[i]: row[i] for i in range(min(len(headers), len(row)))} for row in rows]


def _get_first(mapping: Dict[str, str], names: Iterable[str], default: Any = "") -> Any:
    key = _find_key(mapping, names)
    if key is None:
        return default
    return mapping.get(key, default)


def _optional_number(value: Any) -> float | None:
    number = _strip_uncertainty(value, float("nan"))
    return number if np.isfinite(number) else None


def _site_coordinates(record: Dict[str, str], tags: Iterable[Iterable[str]]) -> np.ndarray | None:
    values = [_optional_number(_get_first(record, axis_tags)) for axis_tags in tags]
    return None if None in values else np.asarray(values, dtype=np.float64)


def _symmetry_from_space_group(name: str | None, number: int | None) -> List[str]:
    if name or number:
        try:
            import gemmi  # type: ignore

            sg = None
            if name:
                sg = gemmi.find_spacegroup_by_name(str(name).strip().strip("'\""))
            if sg is None and number:
                try:
                    sg = gemmi.SpaceGroup(int(number))
                except Exception:
                    sg = None
            if sg is not None:
                ops = sg.operations()
                values: List[str] = []
                for op in ops:
                    try:
                        values.append(str(op.triplet()))
                    except Exception:
                        pass
                if values:
                    return values
        except Exception:
            pass

    key = (name or "").replace("'", "").replace('"', "").replace(" ", "").lower()
    fallbacks = {
        "p1": ["x,y,z"],
        "p-1": ["x,y,z", "-x,-y,-z"],
        "p21": ["x,y,z", "-x,y+1/2,-z"],
        "p21/c": ["x,y,z", "-x,y+1/2,-z+1/2", "-x,-y,-z", "x,-y+1/2,z+1/2"],
        "p21/n": ["x,y,z", "-x+1/2,y+1/2,-z+1/2", "-x,-y,-z", "x+1/2,-y+1/2,z+1/2"],
        "c2/c": ["x,y,z", "-x,y,-z+1/2", "-x,-y,-z", "x,-y,z+1/2", "x+1/2,y+1/2,z", "-x+1/2,y+1/2,-z+1/2", "-x+1/2,-y+1/2,-z", "x+1/2,-y+1/2,z+1/2"],
        "pbca": ["x,y,z", "-x+1/2,-y,z+1/2", "-x,y+1/2,-z+1/2", "x+1/2,-y+1/2,-z", "-x,-y,-z", "x+1/2,y,-z+1/2", "x,-y+1/2,z+1/2", "-x+1/2,y+1/2,z"],
    }
    if key in fallbacks:
        return fallbacks[key]
    if number == 1:
        return ["x,y,z"]
    if number == 2:
        return ["x,y,z", "-x,-y,-z"]
    return []


def parse_cif_symmetry_code(code: Any) -> Optional[Tuple[int, Tuple[int, int, int]]]:
    """Parse the zero-based equivalent of the CIF operation number and its shift."""
    parsed = parse_cif_symmetry_reference(code)
    return None if parsed is None else (parsed[0] - 1, parsed[1])


def _parse_geom_bonds(loops: List[Tuple[List[str], List[List[str]]]]) -> List[CrystalBondRecord]:
    headers, rows = _find_loop(loops, ("_geom_bond_atom_site_label_1", "_geom_bond_atom_site_label_2"))
    records: List[CrystalBondRecord] = []
    for rec in _loop_records(headers, rows):
        label1 = _clean_value(_get_first(rec, ("_geom_bond_atom_site_label_1",), ""))
        label2 = _clean_value(_get_first(rec, ("_geom_bond_atom_site_label_2",), ""))
        if not label1 or not label2 or label1 in {".", "?"} or label2 in {".", "?"}:
            continue
        dist_raw = _get_first(rec, ("_geom_bond_distance",), "")
        dist = None if _is_nullish(dist_raw) else _strip_uncertainty(dist_raw, 0.0)
        sym1 = _clean_value(_get_first(rec, ("_geom_bond_site_symmetry_1",), "")) or None
        sym2 = _clean_value(_get_first(rec, ("_geom_bond_site_symmetry_2",), "")) or None
        records.append(CrystalBondRecord(label1, label2, dist if dist and dist > 0 else None, sym1, sym2, 1, dict(rec)))
    return records


def _parse_geom_hbonds(loops: List[Tuple[List[str], List[List[str]]]]) -> List[CrystalHydrogenBondRecord]:
    headers, rows = _find_loop(loops, ("_geom_hbond_atom_site_label_D", "_geom_hbond_atom_site_label_A"))
    records: List[CrystalHydrogenBondRecord] = []
    for rec in _loop_records(headers, rows):
        donor = _clean_value(_get_first(rec, ("_geom_hbond_atom_site_label_D",), ""))
        hydrogen = _clean_value(_get_first(rec, ("_geom_hbond_atom_site_label_H",), ""))
        acceptor = _clean_value(_get_first(rec, ("_geom_hbond_atom_site_label_A",), ""))
        if _is_nullish(donor) or _is_nullish(acceptor):
            continue
        records.append(
            CrystalHydrogenBondRecord(
                donor=donor,
                hydrogen=hydrogen,
                acceptor=acceptor,
                distance_dh=None if _is_nullish(_get_first(rec, ("_geom_hbond_distance_DH",), "")) else _strip_uncertainty(_get_first(rec, ("_geom_hbond_distance_DH",), ""), 0.0),
                distance_ha=None if _is_nullish(_get_first(rec, ("_geom_hbond_distance_HA",), "")) else _strip_uncertainty(_get_first(rec, ("_geom_hbond_distance_HA",), ""), 0.0),
                distance_da=None if _is_nullish(_get_first(rec, ("_geom_hbond_distance_DA",), "")) else _strip_uncertainty(_get_first(rec, ("_geom_hbond_distance_DA",), ""), 0.0),
                angle_dha=None if _is_nullish(_get_first(rec, ("_geom_hbond_angle_DHA",), "")) else _strip_uncertainty(_get_first(rec, ("_geom_hbond_angle_DHA",), ""), 0.0),
                site_symmetry_acceptor=_clean_value(_get_first(rec, ("_geom_hbond_site_symmetry_A",), "")) or None,
                raw_tags=dict(rec),
            )
        )
    return records


def _validate_crystal_structure(crystal: CrystalStructure, scalars: Dict[str, str], loops: List[Tuple[List[str], List[List[str]]]], loader: str) -> List[CifReadWarning]:
    """Return structured CIF validation warnings.

    The implementation is delegated to crystal/cif_validation.py so the CIF
    reader remains focused on parsing while validation can be tested and
    evolved independently.
    """
    return validate_cif_structure(crystal, scalars, loops, loader=loader)


def _crystal_from_parsed(
    path: str,
    data_name: str,
    scalars: Dict[str, str],
    loops: List[Tuple[List[str], List[List[str]]]],
    *,
    loader: str = "fallback",
) -> CrystalStructure:
    with startup_span(
        "cif.build_crystal", path=str(path), data_name=str(data_name or ""), loop_count=len(loops), loader=str(loader)
    ):
        with perf_span("core.cif.crystal_from_parsed", path=str(path), data_name=str(data_name or ""), loop_count=len(loops)):
            return _crystal_from_parsed_impl(path, data_name, scalars, loops, loader=loader)


def _crystal_from_parsed_impl(
    path: str,
    data_name: str,
    scalars: Dict[str, str],
    loops: List[Tuple[List[str], List[List[str]]]],
    *,
    loader: str = "fallback",
) -> CrystalStructure:
    a = _strip_uncertainty(_get_first(scalars, CELL_A_TAGS, 1.0), 1.0)
    b = _strip_uncertainty(_get_first(scalars, CELL_B_TAGS, 1.0), 1.0)
    c = _strip_uncertainty(_get_first(scalars, CELL_C_TAGS, 1.0), 1.0)
    alpha = _strip_uncertainty(_get_first(scalars, CELL_ALPHA_TAGS, 90.0), 90.0)
    beta = _strip_uncertainty(_get_first(scalars, CELL_BETA_TAGS, 90.0), 90.0)
    gamma = _strip_uncertainty(_get_first(scalars, CELL_GAMMA_TAGS, 90.0), 90.0)
    cell = UnitCell.from_parameters(a, b, c, alpha, beta, gamma)

    atom_headers, atom_rows = _find_loop(loops, ("_atom_site_label", "_atom_site_type_symbol", "_atom_site_fract_x", "_atom_site_Cartn_x"))
    records = _loop_records(atom_headers, atom_rows)
    sites: List[CrystalSite] = []
    unresolved_sites = []
    for rec in records:
        label = _optional_text(_get_first(rec, ATOM_LABEL_TAGS))
        raw_symbol = _get_first(rec, ATOM_SYMBOL_TAGS, label)
        element = _normalized_symbol(_optional_text(raw_symbol) or label or "X")
        frac = _site_coordinates(rec, ATOM_FRAC_TAGS)
        if frac is None:
            cart = _site_coordinates(rec, ATOM_CART_TAGS)
            if cart is None:
                unresolved_sites.append(dict(rec))
                continue
            frac = cell.cart_to_fractional(cart)
        occ = _strip_uncertainty(_get_first(rec, ("_atom_site_occupancy",), 1.0), 1.0)
        uiso = _optional_number(_get_first(rec, ("_atom_site_U_iso_or_equiv",)))
        if uiso is None:
            b_iso = _optional_number(_get_first(rec, ("_atom_site_B_iso_or_equiv",)))
            if b_iso is not None:
                uiso = b_iso / (8.0 * np.pi * np.pi)
        sites.append(
            CrystalSite(
                label=label or f"{element}{len(sites) + 1}",
                element=element,
                frac=frac,
                occupancy=occ,
                disorder_assembly=_optional_text(_get_first(rec, ("_atom_site_disorder_assembly",))),
                disorder_group=_optional_text(_get_first(rec, ("_atom_site_disorder_group",))),
                adp_type=_optional_text(_get_first(rec, ("_atom_site_adp_type",))),
                uiso=uiso,
                raw_tags=dict(rec),
            )
        )

    if not sites:
        raise ValueError("CIFから_atom_site座標を検出できませんでした。")

    aniso_headers, aniso_rows = _find_loop(loops, ("_atom_site_aniso_label", "_atom_site_aniso_U_11", "_atom_site_aniso_B_11"))
    aniso_by_label: Dict[str, Dict[str, str]] = {}
    for rec in _loop_records(aniso_headers, aniso_rows):
        label = _clean_value(_get_first(rec, ("_atom_site_aniso_label",), ""))
        if label:
            aniso_by_label[label] = rec
    for site in sites:
        rec = aniso_by_label.get(site.label)
        if rec is None:
            continue
        site.aniso_raw_tags = dict(rec)
        for kind in ("U", "B"):
            vals = [_optional_number(_get_first(rec, (f"_atom_site_aniso_{kind}_{suffix}",))) for suffix in ("11", "22", "33", "12", "13", "23")]
            if None not in vals:
                site.uij = tensor_from_components(vals, input_kind=kind)
                break

    sym_values: List[str] = []
    sym_ids: List[str] = []
    sym_headers, sym_rows = _find_loop(loops, ("_space_group_symop_operation_xyz", "_symmetry_equiv_pos_as_xyz"))
    for row_number, rec in enumerate(_loop_records(sym_headers, sym_rows), start=1):
        val = _get_first(rec, ("_space_group_symop_operation_xyz", "_symmetry_equiv_pos_as_xyz"), "")
        sym_values.append(_clean_value(val) or "?")
        sym_ids.append(_clean_value(_get_first(rec, ("_space_group_symop_id", "_symmetry_equiv_pos_site_id"), str(row_number))))
    if not sym_values:
        for key in ("_space_group_symop_operation_xyz", "_symmetry_equiv_pos_as_xyz"):
            val = _get_first(scalars, (key,), "")
            if val and not _is_nullish(val):
                sym_values.append(_clean_value(val))
                sym_ids.append(_clean_value(_get_first(scalars, ("_space_group_symop_id", "_symmetry_equiv_pos_site_id"), "1")))
                break

    sg_name = _get_first(scalars, ("_space_group_name_H-M_alt", "_symmetry_space_group_name_H-M"), None)
    sg_hall = _get_first(scalars, ("_space_group_name_Hall", "_symmetry_space_group_name_Hall"), None)
    sg_number_raw = _get_first(scalars, ("_space_group_IT_number", "_symmetry_Int_Tables_number"), "")
    try:
        sg_number = int(float(sg_number_raw)) if sg_number_raw not in {"", ".", "?"} else None
    except Exception:
        sg_number = None

    sg_name_clean = None if _is_nullish(sg_name) else _clean_value(sg_name)
    sg_hall_clean = None if _is_nullish(sg_hall) else _clean_value(sg_hall)
    symmetry_ops, symmetry_metadata = resolve_space_group_symmetry(sg_name_clean, sg_number, sym_values, cif_ids=sym_ids, hall=sg_hall_clean)

    geom_bonds = _parse_geom_bonds(loops)
    geom_hbonds = _parse_geom_hbonds(loops)

    metadata: Dict[str, Any] = {
        "data_block": data_name,
        "cif_loader": loader,
        "space_group_hall": sg_hall_clean,
        "adp_basis": "cif",
        "unresolved_cif_sites": unresolved_sites,
        "unresolved_cif_aniso_labels": [site.label for site in sites if site.aniso_raw_tags and site.uij is None],
        "formula_sum": _get_first(scalars, ("_chemical_formula_sum",), ""),
        "formula_moiety": _get_first(scalars, ("_chemical_formula_moiety",), ""),
        "cell_formula_units_Z": _get_first(scalars, ("_cell_formula_units_Z",), ""),
        "density": _get_first(scalars, ("_exptl_crystal_density_diffrn",), ""),
        "r_factor": _get_first(scalars, ("_refine_ls_R_factor_gt", "_refine_ls_R_factor_all"), ""),
        "wR_factor": _get_first(scalars, ("_refine_ls_wR_factor_ref",), ""),
        "theta_max": _get_first(scalars, ("_diffrn_reflns_theta_max",), ""),
        "raw_scalars": scalars,
        "geom_bonds": [b.__dict__.copy() for b in geom_bonds],
        "geom_hbonds": [h.__dict__.copy() for h in geom_hbonds],
    }
    metadata.update(symmetry_metadata)

    crystal = CrystalStructure(
        name=data_name or Path(path).name,
        path=path,
        cell=cell,
        sites_asym=sites,
        symmetry_ops=symmetry_ops,
        space_group_name=sg_name_clean or sg_hall_clean,
        space_group_number=sg_number,
        metadata=metadata,
        geom_bonds=geom_bonds,
        geom_hbonds=geom_hbonds,
    )
    disorder_summary = summarize_disorder(crystal.sites_asym)
    adp_summary = summarize_adps(crystal.sites_asym)
    crystal.metadata["disorder_summary"] = disorder_summary
    crystal.metadata["adp_summary"] = adp_summary
    from molecule_editor.crystal.lazy_analysis import mark_crystal_analysis_pending

    mark_crystal_analysis_pending(crystal)
    crystal.metadata["symmetry_operations"] = [
        {"id": int(op.op_id), "text": str(op.text), "rotation": np.asarray(op.rotation, dtype=float).tolist(), "translation": np.asarray(op.translation, dtype=float).tolist()}
        for op in crystal.symmetry_ops
    ]
    crystal.metadata["sites_asym"] = [
        {
            "label": site.label,
            "element": site.element,
            "frac": np.asarray(site.frac, dtype=float).tolist(),
            "occupancy": float(site.occupancy),
            "disorder_assembly": site.disorder_assembly,
            "disorder_group": site.disorder_group,
            "adp_type": site.adp_type,
            "uiso": None if site.uiso is None else float(site.uiso),
            "uij": None if site.uij is None else np.asarray(site.uij, dtype=float).tolist(),
        }
        for site in crystal.sites_asym
    ]
    try:
        from molecule_editor.crystal.disorder_adp_ui import disorder_adp_roundtrip_metadata, build_disorder_component_options

        crystal.metadata["cif_roundtrip_metadata"] = disorder_adp_roundtrip_metadata(crystal)
        crystal.metadata["crystal_disorder_components"] = [component.__dict__.copy() for component in build_disorder_component_options(crystal.sites_asym)]
    except Exception:
        pass
    warnings = _validate_crystal_structure(crystal, scalars, loops, loader)
    if symmetry_metadata.get("symmetry_setting_conflict"):
        warnings.append(CifReadWarning("symmetry_setting_conflict", str(symmetry_metadata["symmetry_generation_warning"])))
    if symmetry_metadata.get("cif_symmetry_invalid_operation_ids") or symmetry_metadata.get("cif_symmetry_duplicate_operation_ids"):
        warnings.append(CifReadWarning("unresolved_symmetry_operation", "一部のCIF対称操作の式または操作IDを解決できませんでした。"))
    if unresolved_sites:
        warnings.append(CifReadWarning("unresolved_site_coordinates", f"座標が欠損または不正なsite {len(unresolved_sites)} 個を描画対象から除外しました。"))
    if crystal.metadata["unresolved_cif_aniso_labels"]:
        warnings.append(CifReadWarning("incomplete_anisotropic_adp", f"成分が欠損または不正な異方性ADPが {len(crystal.metadata['unresolved_cif_aniso_labels'])} 個あります。"))
    crystal.read_warnings = warnings
    crystal.metadata["read_warnings"] = warning_dicts(warnings)
    return crystal


def _block_loader_name(path: str) -> str:
    """Return the preferred CIF loader without parsing the file."""

    try:
        import gemmi  # type: ignore  # noqa: F401
    except Exception:
        return "fallback"
    try:
        header = Path(path).read_bytes()[:4096].lower()
    except Exception:
        header = b""
    suffix = Path(path).suffix.lower()
    if suffix in {".cif", ".mcif", ".mmcif"}:
        return "gemmi"
    if b"data_" in header or b"loop_" in header or b"_atom_site" in header:
        return "gemmi"
    return "fallback"


def read_cif_crystals(path: str) -> List[CrystalStructure]:
    """Read every structure-bearing data block from one shared CIF parse."""
    with perf_span("core.cif.read_cif_crystals", path=str(path)):
        return _read_cif_crystals_impl(path)


def _read_cif_crystals_impl(path: str) -> List[CrystalStructure]:
    crystals: List[CrystalStructure] = []
    errors: List[str] = []
    refs = read_cif_block_refs(path)
    total_blocks = len(refs)
    for ref in refs:
        if not ref.structural:
            continue
        try:
            crystal = ref.build_crystal()
        except Exception as exc:
            errors.append(f"data_{ref.data_name or ref.block_index}: {exc}")
            continue
        crystal.metadata["data_block_index"] = int(ref.block_index)
        crystal.metadata["data_block_count"] = total_blocks
        crystals.append(crystal)
    if not crystals:
        detail = "\n".join(errors[:8]) if errors else "data blockが見つかりませんでした。"
        raise ValueError("CIFから読み込み可能な構造を検出できませんでした。\n" + detail)
    return crystals


def read_cif_crystal(path: str) -> CrystalStructure:
    """Read the first structure-bearing data block from a CIF file."""
    return read_cif_crystals(path)[0]
