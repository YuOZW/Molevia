from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Sequence, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np
    import molecule_editor.vtk_minimal as vtk

from molecule_editor.config.constants import BOHR_TO_ANGSTROM, MAX_ATOMS
from molecule_editor.core.models import Atom, Bond, CubeData, Molecule, normalize_bond_order
from molecule_editor.core.frame_topology import (
    AtomRecord,
    SharedFrameTopology,
    TopologyCompatibilityAssessment,
    atom_records,
    lazy_frame_from_atoms,
    molecule_atom_count,
)
from molecule_editor.core.documents import DocumentKind, annotate_document_kind, apply_loaded_file_editability_policy, document_kind_for_molecule, document_label
from molecule_editor.core.document_options import DocumentLoadOptions, coerce_load_options
from molecule_editor.core.performance import perf_span
from molecule_editor.core.startup_trace import startup_duration, startup_span, startup_timer, startup_traced
from molecule_editor.core.parser_progress import check_parser_cancelled, report_parser_progress

ATOMIC_NUMBER_TO_SYMBOL = [
    "",
    'H', 'He', 'Li', 'Be', 'B', 'C', 'N', 'O', 'F', 'Ne', 'Na', 'Mg', 'Al', 'Si', 'P', 'S', 'Cl', 'Ar',
    'K', 'Ca', 'Sc', 'Ti', 'V', 'Cr', 'Mn', 'Fe', 'Co', 'Ni', 'Cu', 'Zn', 'Ga', 'Ge', 'As', 'Se', 'Br', 'Kr',
    'Rb', 'Sr', 'Y', 'Zr', 'Nb', 'Mo', 'Tc', 'Ru', 'Rh', 'Pd', 'Ag', 'Cd', 'In', 'Sn', 'Sb', 'Te', 'I', 'Xe',
    'Cs', 'Ba', 'La', 'Ce', 'Pr', 'Nd', 'Pm', 'Sm', 'Eu', 'Gd', 'Tb', 'Dy', 'Ho', 'Er', 'Tm', 'Yb', 'Lu', 'Hf',
    'Ta', 'W', 'Re', 'Os', 'Ir', 'Pt', 'Au', 'Hg', 'Tl', 'Pb', 'Bi', 'Po', 'At', 'Rn', 'Fr', 'Ra', 'Ac', 'Th',
    'Pa', 'U', 'Np', 'Pu', 'Am', 'Cm', 'Bk', 'Cf', 'Es', 'Fm', 'Md', 'No', 'Lr', 'Rf', 'Db', 'Sg', 'Bh', 'Hs',
    'Mt', 'Ds', 'Rg', 'Cn', 'Nh', 'Fl', 'Mc', 'Lv', 'Ts', 'Og',
]
SYMBOL_TO_ATOMIC_NUMBER = {s: i for i, s in enumerate(ATOMIC_NUMBER_TO_SYMBOL) if s}


def normalized_symbol(raw: str) -> str:
    s = raw.strip().strip("'").strip('"')
    if not s:
        return "X"
    if re.fullmatch(r"\d+", s):
        n = int(s)
        return ATOMIC_NUMBER_TO_SYMBOL[n] if 0 < n < len(ATOMIC_NUMBER_TO_SYMBOL) else "X"
    # Remove common atom-name suffix/prefix noise.
    m = re.search(r"[A-Za-z]{1,2}", s)
    token = m.group(0) if m else s
    token = token[0].upper() + token[1:].lower()
    if token in SYMBOL_TO_ATOMIC_NUMBER:
        return token
    token = token[0]
    return token.upper() if token.upper() in SYMBOL_TO_ATOMIC_NUMBER else token


def _ensure_atom_limit(n_atoms: int, path: str = "") -> None:
    if n_atoms > MAX_ATOMS:
        where = f" in {path}" if path else ""
        raise ValueError(f"このエディタは最大 {MAX_ATOMS:,} 原子までです{where}。ファイルには {n_atoms:,} 原子があります。")


def _finalize_molecule(mol: Molecule, infer: bool = True, options: DocumentLoadOptions | None = None) -> Molecule:
    _startup_started = startup_timer()
    opts = coerce_load_options(options)
    _ensure_atom_limit(len(mol.atoms), mol.path)
    if infer and not mol.bonds:
        from molecule_editor.core.bonds import infer_bonds
        from molecule_editor.core.bond_order_inference import mark_inferred_bond_connectivity

        infer_bonds(mol)
        mark_inferred_bond_connectivity(mol, source="distance")
    if infer:
        from molecule_editor.core.bond_order_inference import (
            apply_auto_bond_order_inference,
            mark_bond_order_inference_pending,
            should_defer_bond_order_inference,
        )

        if should_defer_bond_order_inference(mol, mode=opts.auto_bond_order_inference):
            mark_bond_order_inference_pending(mol, mode=opts.auto_bond_order_inference)
        else:
            apply_auto_bond_order_inference(mol, mode=opts.auto_bond_order_inference)
    result = annotate_document_kind(mol)
    startup_duration("molecule_io.finalize", _startup_started, atom_count=len(mol.atoms), bond_count=len(mol.bonds), infer=bool(infer))
    return result


@dataclass
class _PendingXYZTopologyFrame:
    molecule: Molecule
    records: tuple[AtomRecord, ...]
    frame_index: int
    line_start: int
    line_end: int
    assessment: TopologyCompatibilityAssessment


def _bond_pair_set_from_topology(topology: SharedFrameTopology | None) -> set[tuple[int, int]]:
    if topology is None:
        return set()
    return {(min(i, j), max(i, j)) for i, j, _order in topology.bonds}


def _bond_pair_set_from_molecule(molecule: Molecule) -> set[tuple[int, int]]:
    return {(min(int(bond.i), int(bond.j)), max(int(bond.i), int(bond.j))) for bond in molecule.bonds}


def _trace_topology_assessment(
    assessment: TopologyCompatibilityAssessment,
    started: float,
    *,
    source_format: str,
    frame_index: int,
    atom_count: int,
) -> None:
    startup_duration(
        "frame_topology.compatibility",
        started,
        source_format=source_format,
        frame_index=frame_index,
        atom_count=atom_count,
        compatible=assessment.compatible,
        reason=assessment.primary_reason,
        reasons=list(assessment.reasons),
        requires_confirmation=assessment.requires_confirmation,
        signatures=[list(signature) for signature in assessment.signatures],
        details=assessment.details,
    )


def read_xyz_all(path: str, options: DocumentLoadOptions | None = None) -> List[Molecule]:
    _startup_total = startup_timer()
    opts = coerce_load_options(options)
    with startup_span("molecule_io.xyz.read_text", path=str(path)):
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    mols: List[Molecule] = []
    i = 0
    frame = 1
    topology: SharedFrameTopology | None = None
    topology_segment = 0
    pending: _PendingXYZTopologyFrame | None = None
    fallback_reason_counts: Counter[str] = Counter()

    def share_frame(
        molecule: Molecule,
        records: tuple[AtomRecord, ...],
        *,
        frame_index: int,
        line_start: int,
        line_end: int,
        transient_assessment: TopologyCompatibilityAssessment | None = None,
    ) -> None:
        assert topology is not None
        if transient_assessment is not None:
            molecule.metadata.update(
                {
                    "topology_hysteresis_action": "transient_shared",
                    "topology_compatibility_reason": transient_assessment.primary_reason,
                    "topology_compatibility_reasons": list(transient_assessment.reasons),
                    "topology_compatibility_signatures": [list(item) for item in transient_assessment.signatures],
                    "topology_compatibility_details": dict(transient_assessment.details),
                }
            )
        with startup_span(
            "frame_topology.shared",
            source_format="xyz",
            frame_index=frame_index,
            atom_count=len(records),
            topology_hysteresis_action=("transient_shared" if transient_assessment is not None else "compatible"),
        ):
            shared = lazy_frame_from_atoms(molecule, topology, line_start=line_start, line_end=line_end)
        mols.append(shared)

    def commit_anchor(
        molecule: Molecule,
        records: tuple[AtomRecord, ...],
        *,
        frame_index: int,
        has_following_frame: bool,
        assessment: TopologyCompatibilityAssessment | None,
        hysteresis_action: str,
    ) -> None:
        nonlocal topology, topology_segment
        previous_topology = topology
        span_name = "frame_topology.anchor" if assessment is None else "frame_topology.fallback"
        started = startup_timer()
        finalized = _finalize_molecule(molecule, options=opts)

        reasons: list[str] = []
        if assessment is not None:
            reasons = list(assessment.reasons) or ["unknown"]
            if _bond_pair_set_from_topology(previous_topology) != _bond_pair_set_from_molecule(finalized):
                if "topology_hash_mismatch" not in reasons:
                    reasons.append("topology_hash_mismatch")
            finalized.metadata.update(
                {
                    "topology_fallback_reason": reasons[0],
                    "topology_fallback_reasons": reasons,
                    "topology_fallback_signatures": [list(item) for item in assessment.signatures],
                    "topology_fallback_details": dict(assessment.details),
                    "topology_hysteresis_action": hysteresis_action,
                }
            )
            fallback_reason_counts.update(reasons)

        startup_duration(
            span_name,
            started,
            source_format="xyz",
            frame_index=frame_index,
            atom_count=len(records),
            reason=(reasons[0] if reasons else "initial_topology"),
            reasons=reasons,
            hysteresis_action=hysteresis_action,
        )

        topology_segment += 1
        topology = None
        if has_following_frame:
            with startup_span(
                "frame_topology.build",
                source_format="xyz",
                frame_index=frame_index,
                atom_count=len(records),
            ):
                topology = SharedFrameTopology.from_molecule(finalized, segment=topology_segment)
            finalized.metadata.update(
                {
                    "shared_topology_segment": topology_segment,
                    "shared_frame_topology_anchor": True,
                    "lazy_frame_atom_count": len(records),
                    "lazy_frame_bond_count": len(finalized.bonds),
                }
            )
        elif assessment is not None:
            finalized.metadata["shared_topology_segment"] = topology_segment
        mols.append(finalized)

    while i < len(lines):
        while i < len(lines) and not lines[i].strip():
            i += 1
        if i >= len(lines):
            break
        try:
            n_atoms = int(lines[i].strip().split()[0])
        except Exception as exc:
            raise ValueError(f"XYZの{ i + 1 }行目に原子数がありません。") from exc
        _ensure_atom_limit(n_atoms, path)
        if i + n_atoms + 1 >= len(lines):
            raise ValueError("XYZファイルが原子数指定より短いです。")
        comment = lines[i + 1].strip()
        _startup_parse = startup_timer()
        atoms: List[Atom] = []
        for line_no, line in enumerate(lines[i + 2:i + 2 + n_atoms], start=i + 3):
            parts = line.split()
            if len(parts) < 4:
                raise ValueError(f"不正なXYZ原子行 {line_no}: {line!r}")
            try:
                atoms.append(Atom(normalized_symbol(parts[0]), float(parts[1]), float(parts[2]), float(parts[3])))
            except ValueError as exc:
                raise ValueError(f"XYZ座標の数値変換に失敗しました {line_no}: {line!r}") from exc
        startup_duration("molecule_io.xyz.parse", _startup_parse, path=str(path), frame=frame, atom_count=n_atoms)
        name = Path(path).name if frame == 1 and i + 2 + n_atoms >= len(lines) else f"{Path(path).name} frame {frame}"
        metadata = {"tree_kind": "frame", "frame_index": frame, "file_path": path}
        molecule = Molecule(name=name, path=path, atoms=atoms, source_format="xyz", comment=comment, metadata=metadata)
        next_i = i + n_atoms + 2
        probe_i = next_i
        while probe_i < len(lines) and not lines[probe_i].strip():
            probe_i += 1
        has_following_frame = probe_i < len(lines)
        records = atom_records(atoms)

        while True:
            if topology is None:
                commit_anchor(
                    molecule,
                    records,
                    frame_index=frame,
                    has_following_frame=has_following_frame,
                    assessment=None,
                    hysteresis_action="initial",
                )
                break

            assessment_started = startup_timer()
            assessment = topology.assess_compatibility(records)
            _trace_topology_assessment(
                assessment,
                assessment_started,
                source_format="xyz",
                frame_index=frame,
                atom_count=n_atoms,
            )

            if pending is not None:
                if assessment.compatible:
                    share_frame(
                        pending.molecule,
                        pending.records,
                        frame_index=pending.frame_index,
                        line_start=pending.line_start,
                        line_end=pending.line_end,
                        transient_assessment=pending.assessment,
                    )
                    with startup_span(
                        "frame_topology.hysteresis_resolved",
                        source_format="xyz",
                        frame_index=pending.frame_index,
                        reason=pending.assessment.primary_reason,
                    ):
                        pass
                    pending = None
                elif assessment.confirms(pending.assessment):
                    confirmed = pending
                    pending = None
                    with startup_span(
                        "frame_topology.hysteresis_confirmed",
                        source_format="xyz",
                        frame_index=confirmed.frame_index,
                        confirming_frame_index=frame,
                        reason=confirmed.assessment.primary_reason,
                    ):
                        commit_anchor(
                            confirmed.molecule,
                            confirmed.records,
                            frame_index=confirmed.frame_index,
                            has_following_frame=True,
                            assessment=confirmed.assessment,
                            hysteresis_action="confirmed",
                        )
                    # Reassess the current frame against the newly inferred segment.
                    continue
                else:
                    share_frame(
                        pending.molecule,
                        pending.records,
                        frame_index=pending.frame_index,
                        line_start=pending.line_start,
                        line_end=pending.line_end,
                        transient_assessment=pending.assessment,
                    )
                    with startup_span(
                        "frame_topology.hysteresis_resolved",
                        source_format="xyz",
                        frame_index=pending.frame_index,
                        reason=pending.assessment.primary_reason,
                        resolution="different_candidate",
                    ):
                        pass
                    pending = None

            if assessment.compatible:
                share_frame(
                    molecule,
                    records,
                    frame_index=frame,
                    line_start=i,
                    line_end=i + n_atoms + 2,
                )
                break

            if not assessment.requires_confirmation:
                commit_anchor(
                    molecule,
                    records,
                    frame_index=frame,
                    has_following_frame=has_following_frame,
                    assessment=assessment,
                    hysteresis_action="immediate",
                )
                break

            if has_following_frame:
                pending = _PendingXYZTopologyFrame(
                    molecule=molecule,
                    records=records,
                    frame_index=frame,
                    line_start=i,
                    line_end=i + n_atoms + 2,
                    assessment=assessment,
                )
                with startup_span(
                    "frame_topology.hysteresis_pending",
                    source_format="xyz",
                    frame_index=frame,
                    reason=assessment.primary_reason,
                    reasons=list(assessment.reasons),
                ):
                    pass
                break

            commit_anchor(
                molecule,
                records,
                frame_index=frame,
                has_following_frame=False,
                assessment=assessment,
                hysteresis_action="end_of_trajectory",
            )
            break

        i = next_i
        frame += 1

    if pending is not None:
        # Defensive only: the final parsed frame is handled above with
        # ``has_following_frame=False``, so normal input cannot leave a pending
        # candidate.
        commit_anchor(
            pending.molecule,
            pending.records,
            frame_index=pending.frame_index,
            has_following_frame=False,
            assessment=pending.assessment,
            hysteresis_action="end_of_trajectory",
        )

    if not mols:
        raise ValueError("空のXYZファイルです。")
    frame_count = len(mols)
    fallback_counts = dict(sorted(fallback_reason_counts.items()))
    for mol in mols:
        mol.metadata.setdefault("frame_count", frame_count)
        mol.metadata.setdefault("multi_structure_count", frame_count)
        mol.metadata.setdefault("shared_topology_segment_count", topology_segment)
        mol.metadata.setdefault("topology_fallback_reason_counts", dict(fallback_counts))
    startup_duration(
        "molecule_io.xyz.total",
        _startup_total,
        path=str(path),
        frame_count=frame_count,
        atom_count=sum(molecule_atom_count(mol) for mol in mols),
        topology_segment_count=topology_segment,
        topology_fallback_reason_counts=fallback_counts,
    )
    return mols


def read_xyz(path: str, options: DocumentLoadOptions | None = None) -> Molecule:
    return read_xyz_all(path, options)[0]


def read_gaussian_input(path: str, options: DocumentLoadOptions | None = None) -> Molecule:
    from molecule_editor.core.grrm17_reader import is_grrm17_input, read_grrm17_input

    if is_grrm17_input(path):
        return read_grrm17_input(path, options)
    opts = coerce_load_options(options)
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    charge_mult_index = -1
    for i, line in enumerate(lines):
        if re.match(r"^\s*[-+]?\d+\s+\d+\s*$", line):
            charge_mult_index = i
            break
    if charge_mult_index < 0:
        raise ValueError("Gaussian入力の電荷・多重度行を検出できませんでした。")
    atoms: List[Atom] = []
    for line in lines[charge_mult_index + 1:]:
        if not line.strip():
            break
        parts = line.replace(",", " ").split()
        if len(parts) < 4:
            continue
        try:
            atoms.append(Atom(normalized_symbol(parts[0]), float(parts[-3]), float(parts[-2]), float(parts[-1])))
        except ValueError:
            continue
    if not atoms:
        raise ValueError("Gaussian入力から座標を検出できませんでした。")
    mol = Molecule(name=Path(path).name, path=path, atoms=atoms, source_format="gaussian_input")
    return _finalize_molecule(mol, options=opts)


def read_pdb(path: str, options: DocumentLoadOptions | None = None) -> Molecule:
    opts = coerce_load_options(options)
    try:
        from molecule_editor.core import rdkit_io

        mol = rdkit_io.read_pdb(path, opts)
        return _finalize_molecule(mol, infer=True, options=opts)
    except Exception:
        pass

    atoms: List[Atom] = []
    bonds: List[Bond] = []
    serial_to_idx: dict[int, int] = {}
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        rec = line[:6].strip()
        if rec in {"ATOM", "HETATM"}:
            try:
                serial = int(line[6:11])
                x, y, z = float(line[30:38]), float(line[38:46]), float(line[46:54])
            except ValueError:
                continue
            element = line[76:78].strip() if len(line) >= 78 else ""
            if not element:
                element = re.sub(r"[^A-Za-z]", "", line[12:16]).strip()[:2]
            serial_to_idx[serial] = len(atoms)
            atoms.append(Atom(normalized_symbol(element), x, y, z))
        elif rec == "CONECT":
            parts = line.split()
            if len(parts) >= 3:
                try:
                    i_serial = int(parts[1])
                    for p in parts[2:]:
                        j_serial = int(p)
                        if i_serial in serial_to_idx and j_serial in serial_to_idx:
                            a, b = sorted((serial_to_idx[i_serial], serial_to_idx[j_serial]))
                            if a != b and not any(x.i == a and x.j == b for x in bonds):
                                bonds.append(Bond(a, b, 1))
                except ValueError:
                    pass
    if not atoms:
        raise ValueError("PDBから原子座標を検出できませんでした。")
    mol = Molecule(name=Path(path).name, path=path, atoms=atoms, bonds=bonds, source_format="pdb")
    return _finalize_molecule(mol, infer=True, options=opts)


def _read_mol_block(block: Sequence[str], name: str, path: str, source_format: str) -> Molecule:
    if len(block) < 4:
        raise ValueError("MOL/SDFブロックが短すぎます。")
    counts = block[3]
    try:
        n_atoms = int(counts[0:3])
        n_bonds = int(counts[3:6])
    except ValueError as exc:
        raise ValueError("V2000のcounts lineを読めません。V3000はこの簡易パーサでは未対応です。") from exc
    _ensure_atom_limit(n_atoms, path)
    atoms: List[Atom] = []
    for line in block[4:4 + n_atoms]:
        try:
            x, y, z = float(line[0:10]), float(line[10:20]), float(line[20:30])
            symbol = normalized_symbol(line[31:34].strip())
            atoms.append(Atom(symbol, x, y, z))
        except ValueError:
            parts = line.split()
            if len(parts) >= 4:
                atoms.append(Atom(normalized_symbol(parts[3]), float(parts[0]), float(parts[1]), float(parts[2])))
    bonds: List[Bond] = []
    for line in block[4 + n_atoms:4 + n_atoms + n_bonds]:
        try:
            i = int(line[0:3]) - 1
            j = int(line[3:6]) - 1
            order = int(line[6:9])
            if 0 <= i < len(atoms) and 0 <= j < len(atoms):
                a, b = sorted((i, j))
                bonds.append(Bond(a, b, normalize_bond_order(order)))
        except ValueError:
            pass
    metadata = {"explicit_bond_orders": True, "bond_order_source": source_format} if bonds else {}
    return Molecule(name=name, path=path, atoms=atoms, bonds=bonds, source_format=source_format, comment=block[1].strip() if len(block) > 1 else "", metadata=metadata)


def read_mol(path: str, options: DocumentLoadOptions | None = None) -> Molecule:
    opts = coerce_load_options(options)
    try:
        from molecule_editor.core import rdkit_io

        mol = rdkit_io.read_mol(path, opts)
        return _finalize_molecule(mol, infer=True, options=opts)
    except Exception:
        block = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
        return _finalize_molecule(_read_mol_block(block, Path(path).name, path, "mol"), infer=True, options=opts)


def read_sdf_all(path: str, options: DocumentLoadOptions | None = None) -> List[Molecule]:
    opts = coerce_load_options(options)
    try:
        from molecule_editor.core import rdkit_io

        return [_finalize_molecule(mol, infer=True, options=opts) for mol in rdkit_io.read_sdf_all(path, opts)]
    except Exception:
        pass

    text = Path(path).read_text(encoding="utf-8", errors="replace")
    blocks: List[List[str]] = []
    for raw_block in text.split("$$$$"):
        if not raw_block.strip():
            continue
        block = raw_block.splitlines()
        # Concatenating SDF records often leaves a blank line between the previous
        # record terminator and the next molecule title.  MOL V2000 counts lines
        # are position-sensitive, so remove record-boundary padding rather than
        # letting it shift the title/program/comment/counts rows.
        while block and not block[0].strip():
            block.pop(0)
        while block and not block[-1].strip():
            block.pop()
        if block:
            blocks.append(block)
    mols: List[Molecule] = []
    for i, block in enumerate(blocks, start=1):
        name = block[0].strip() if block and block[0].strip() else f"{Path(path).name} molecule {i}"
        mol = _finalize_molecule(_read_mol_block(block, name, path, "sdf"), infer=True, options=opts)
        mol.metadata.update({"tree_kind": "frame", "frame_index": i, "file_path": path})
        mols.append(mol)
    if not mols:
        raise ValueError("SDFにMOLブロックがありません。")
    return mols


def read_mol2(path: str, options: DocumentLoadOptions | None = None) -> Molecule:
    opts = coerce_load_options(options)
    try:
        from molecule_editor.core import rdkit_io

        mol = rdkit_io.read_mol2(path, opts)
        return _finalize_molecule(mol, infer=True, options=opts)
    except Exception:
        pass

    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    atoms: List[Atom] = []
    bonds: List[Bond] = []
    atom_id_to_idx: dict[int, int] = {}
    section = ""
    for line in lines:
        if line.startswith("@<TRIPOS>"):
            section = line.upper().replace("@<TRIPOS>", "").strip()
            continue
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split()
        if section == "ATOM" and len(parts) >= 6:
            try:
                atom_id = int(parts[0])
                x, y, z = float(parts[2]), float(parts[3]), float(parts[4])
                typ = parts[5].split(".")[0]
                symbol = normalized_symbol(typ if typ else parts[1])
                charge = float(parts[-1]) if len(parts) >= 9 else 0.0
                atom_id_to_idx[atom_id] = len(atoms)
                atoms.append(Atom(symbol, x, y, z, charge))
            except ValueError:
                pass
        elif section == "BOND" and len(parts) >= 4:
            try:
                i = atom_id_to_idx[int(parts[1])]
                j = atom_id_to_idx[int(parts[2])]
                raw = parts[3].lower()
                order = 4 if raw in {"ar", "am"} else (1 if raw not in {"2", "3", "4"} else int(raw))
                a, b = sorted((i, j))
                bonds.append(Bond(a, b, order))
            except Exception:
                pass
    if not atoms:
        raise ValueError("MOL2から原子座標を検出できませんでした。")
    metadata = {"explicit_bond_orders": True, "bond_order_source": "mol2"} if bonds else {}
    mol = Molecule(Path(path).name, path, atoms, bonds, source_format="mol2", metadata=metadata)
    if opts.preserve_mol2_atom_types:
        atom_props = []
        for line in lines:
            if line.startswith("@<TRIPOS>"):
                section = line.upper().replace("@<TRIPOS>", "").strip()
                continue
            if section == "ATOM" and line.strip() and not line.lstrip().startswith("#"):
                parts = line.split()
                if len(parts) >= 6:
                    atom_props.append({"mol2_atom_type": parts[5]})
        if atom_props:
            mol.metadata["atom_properties"] = atom_props
    return _finalize_molecule(mol, infer=True, options=opts)


def _cell_matrix(a: float, b: float, c: float, alpha: float, beta: float, gamma: float):
    import numpy as np
    ar, br, gr = map(math.radians, (alpha, beta, gamma))
    va = np.array([a, 0.0, 0.0], dtype=np.float64)
    vb = np.array([b * math.cos(gr), b * math.sin(gr), 0.0], dtype=np.float64)
    cx = c * math.cos(br)
    cy = c * (math.cos(ar) - math.cos(br) * math.cos(gr)) / max(math.sin(gr), 1e-12)
    cz2 = max(c * c - cx * cx - cy * cy, 0.0)
    vc = np.array([cx, cy, math.sqrt(cz2)], dtype=np.float64)
    return np.vstack([va, vb, vc])


@startup_traced("cif.reader_total")
def read_cif_all(path: str, options: DocumentLoadOptions | None = None) -> List[Molecule]:
    """Read CIF blocks with metadata-first lazy crystal construction.

    The selected/first structural block is materialized so the user gets an
    immediate 3D view.  Other structural blocks are represented by lightweight
    placeholders and materialized only when selected.  This avoids running
    ``crystal_from_parsed`` for every data block during file-open feedback.
    """
    from molecule_editor.crystal.cif_lazy_display import build_lazy_cif_block_placeholder
    from molecule_editor.crystal.cif_reader import read_cif_block_refs
    from molecule_editor.crystal.initial_display import build_initial_cif_display_molecule

    opts = coerce_load_options(options)
    with perf_span("core.molecule_io.read_cif_all", path=str(path)):
        report_parser_progress(opts, "cif_read_start", current=0, total=1, path=str(path), parser="cif")
        check_parser_cancelled(opts, phase="cif_read_start", path=str(path))
        refs = [ref for ref in read_cif_block_refs(path, opts) if getattr(ref, "structural", False)]
        report_parser_progress(opts, "cif_block_refs_ready", current=1, total=max(1, len(refs)), path=str(path), parser="cif", block_count=len(refs))
        if not refs:
            raise ValueError("CIFから読み込み可能なdata blockを検出できませんでした。")
        mols: List[Molecule] = []
        errors: List[str] = []
        first_materialized = False
        for ref in refs:
            check_parser_cancelled(opts, phase="cif_materialize_block", path=str(path))
            report_parser_progress(opts, "cif_block_prepare", current=int(ref.block_index), total=max(1, len(refs)), path=str(path), parser="cif", block_index=int(ref.block_index))
            if not first_materialized:
                try:
                    crystal = ref.build_crystal()
                except Exception as exc:
                    errors.append(f"data_{ref.data_name or ref.block_index}: {exc}")
                    continue
                with startup_span(
                    "cif.initial_display", path=str(path), block_index=int(ref.block_index), mode="asymmetric"
                ):
                    with perf_span(
                        "core.molecule_io.read_cif_all.build_initial_display_molecule",
                        path=str(path),
                        block_index=int(ref.block_index),
                        mode="asymmetric",
                    ):
                        mol = build_initial_cif_display_molecule(crystal, color_by_molecule=bool(opts.cif_color_by_molecule))
                first_materialized = True
                mol.metadata["cif_metadata_first_load"] = True
                mol.metadata["cif_lazy_block_resolved"] = True
                mol.metadata["cif_lazy_block_source"] = "alpha_1.1.131"
            else:
                with startup_span(
                    "cif.lazy_placeholder", path=str(path), block_index=int(ref.block_index), data_name=str(ref.data_name or "")
                ):
                    mol = build_lazy_cif_block_placeholder(ref, color_by_molecule=bool(opts.cif_color_by_molecule))
            mol.metadata["file_path"] = str(path)
            mol.metadata["cif_data_block_index"] = int(ref.block_index)
            mol.metadata["cif_data_block_count"] = len(refs)
            mol.metadata["cif_data_block_name"] = ref.data_name or f"data_{ref.block_index}"
            mol.metadata.setdefault(
                "cif_lazy_payload",
                {"packing": True, "contacts": True, "void": True, "morphology": True, "publication": True, "source": "alpha_1.1.131"},
            )
            annotate_document_kind(mol, DocumentKind.CRYSTAL)
            mols.append(mol)
        if not mols:
            detail = "\n".join(errors[:8]) if errors else "data blockが見つかりませんでした。"
            raise ValueError("CIFから読み込み可能な構造を検出できませんでした。\n" + detail)
        report_parser_progress(opts, "cif_read_done", current=len(mols), total=max(1, len(refs)), path=str(path), parser="cif", molecule_count=len(mols))
        return mols


def read_cif(path: str) -> Molecule:
    """Read the first structure-bearing CIF data block.

    Kept for code paths that expect a single Molecule.  File opening uses
    read_cif_all() so multi-structure CIFs are not truncated.
    """
    return read_cif_all(path)[0]



def read_cube_structure(path: str) -> Molecule:
    """Read a Gaussian cube as a calculation-viewer structure with scalar data."""
    with perf_span("core.molecule_io.read_cube_structure", path=str(path)):
        return _read_cube_structure_impl(path)


def _cube_dataset_kind_and_label(path: str, header, dataset_index: int) -> tuple[str, str, int | None]:
    dataset_ids = tuple(int(value) for value in getattr(header, "dataset_ids", ()) or ())
    dataset_id = dataset_ids[dataset_index] if dataset_index < len(dataset_ids) else None
    text = (header.title + " " + header.comment).lower()
    kind = "orbital" if dataset_ids or any(k in text for k in ("orbital", "mo ", "homo", "lumo")) else "scalar"
    base_label = header.title.strip() or Path(path).name
    label = f"{base_label} [MO {dataset_id}]" if dataset_id is not None else base_label
    return kind, label, dataset_id


def _cube_metadata(path: str, header, cube: CubeData, *, dataset_index: int) -> dict:
    dataset_ids = [int(value) for value in getattr(header, "dataset_ids", ()) or ()]
    dataset_id = dataset_ids[dataset_index] if dataset_index < len(dataset_ids) else None
    return {
        "kind": cube.kind,
        "label": cube.label,
        "scalar_range": cube.scalar_range,
        "dataset_count": int(getattr(header, "values_per_voxel", 1) or 1),
        "dataset_ids": dataset_ids,
        "active_dataset_index": int(dataset_index),
        "active_dataset_id": dataset_id,
        "coordinate_units": str(getattr(header, "coordinate_units", "bohr")),
        "source_path": str(path),
    }


def _read_cube_structure_impl(path: str) -> Molecule:
    from molecule_editor.core.cube_fast import parse_cube_grid_file

    header, grid, cube_range = parse_cube_grid_file(path, dataset_index=0)
    _ensure_atom_limit(header.n_atoms, path)
    atoms: List[Atom] = []
    for atom in header.atoms:
        atomic_number = int(atom.atomic_number)
        sym = ATOMIC_NUMBER_TO_SYMBOL[atomic_number] if 0 < atomic_number < len(ATOMIC_NUMBER_TO_SYMBOL) else "X"
        atoms.append(Atom(sym, atom.x, atom.y, atom.z, charge=atom.charge))

    cube = _cube_data_from_grid(path, header, grid, cube_range)
    kind, label, _dataset_id = _cube_dataset_kind_and_label(path, header, 0)
    cube.kind = kind
    cube.label = label
    mol = Molecule(
        name=Path(path).name,
        path=path,
        atoms=atoms,
        cube=cube,
        source_format="cube",
        comment=(header.comment.strip() or "Gaussian cube"),
        read_only=True,
        metadata={
            "tree_kind": "cube",
            "file_path": path,
            "cube": _cube_metadata(path, header, cube, dataset_index=0),
            "cube_fast_parser": {
                "source": "beta_1.2.38",
                "dimensions": header.dimensions,
                "deferred_header_only": False,
                "dataset_count": int(header.values_per_voxel),
                "dataset_ids": [int(value) for value in header.dataset_ids],
                "coordinate_units": header.coordinate_units,
            },
            "calculation_overview": {"source_path": str(path), "file_name": Path(path).name, "program": "Cube"},
        },
    )
    return _finalize_molecule(mol)


def select_cube_dataset(mol: Molecule, dataset_index: int) -> CubeData:
    """Load and activate one scalar dataset from a cube-backed molecule."""
    if mol is None or str(getattr(mol, "source_format", "")).lower() != "cube":
        raise ValueError("Cube dataset selection requires a cube-backed molecule")
    path = str(getattr(mol, "path", "") or mol.metadata.get("file_path") or "")
    if not path:
        raise ValueError("Cube dataset source path is unavailable")
    from molecule_editor.core.cube_fast import parse_cube_grid_file

    header, grid, cube_range = parse_cube_grid_file(path, dataset_index=int(dataset_index))
    cube = _cube_data_from_grid(path, header, grid, cube_range)
    kind, label, _dataset_id = _cube_dataset_kind_and_label(path, header, int(dataset_index))
    cube.kind = kind
    cube.label = label
    mol.cube = cube
    metadata = mol.metadata.setdefault("cube", {})
    metadata.clear()
    metadata.update(_cube_metadata(path, header, cube, dataset_index=int(dataset_index)))
    return cube


@startup_traced("output_log.reader_total")
def read_output_log_all(path: str, options: DocumentLoadOptions | None = None) -> List[Molecule]:
    """Read a calculation output file using program sniffers.

    Kept separate from ``read_structure_file`` so the lazy reader dispatcher can
    import only this module when a .log/.out file is actually opened.
    """
    opts = coerce_load_options(options)
    report_parser_progress(opts, "output_log_sniff_start", current=0, total=1, path=str(path), parser="output_log")
    check_parser_cancelled(opts, phase="output_log_sniff_start", path=str(path))
    from molecule_editor.core.lammps_log import is_lammps_log, read_lammps_log_all
    from molecule_editor.core.xtb_results import is_xtb_output, read_xtb_results_all
    from molecule_editor.core.psi4_output import is_psi4_output, read_psi4_output_all
    from molecule_editor.core.qchem_output import is_qchem_output, read_qchem_output_all
    from molecule_editor.core.cp2k_output import is_cp2k_output, read_cp2k_output_all
    from molecule_editor.core.orca_log import is_orca_output, read_orca_output_all
    from molecule_editor.core.grrm17_reader import is_grrm17_output, read_grrm17_log_all

    if is_grrm17_output(path):
        all_mols = read_grrm17_log_all(path, opts)
    elif is_lammps_log(path):
        all_mols = read_lammps_log_all(path)
    elif is_xtb_output(path):
        all_mols = read_xtb_results_all(path)
    elif is_psi4_output(path):
        all_mols = read_psi4_output_all(path)
    elif is_qchem_output(path):
        all_mols = read_qchem_output_all(path)
    elif is_cp2k_output(path):
        all_mols = read_cp2k_output_all(path)
    elif is_orca_output(path):
        all_mols = read_orca_output_all(path)
    else:
        from molecule_editor.core.gaussian_log import read_gaussian_log_all

        all_mols = read_gaussian_log_all(path, opts)
    report_parser_progress(opts, "output_log_read_done", current=1, total=1, path=str(path), parser="output_log", molecule_count=len(all_mols))
    return all_mols if opts.read_intermediate_geometries else [all_mols[-1]]

def read_structure_file(path: str, options: DocumentLoadOptions | None = None) -> List[Molecule]:
    opts = coerce_load_options(options)
    suffix = Path(path).suffix.lower()
    if suffix == ".xyz":
        mols = read_xyz_all(path, opts)
    elif suffix in {".log", ".out"}:
        mols = read_output_log_all(path, opts)
    elif suffix in {".dump", ".lammpstrj"}:
        from molecule_editor.core.lammps_dump import read_lammps_dump_all

        all_mols = read_lammps_dump_all(path)
        mols = all_mols if opts.read_intermediate_geometries else [all_mols[-1]]
    elif suffix in {".fchk", ".fch"}:
        from molecule_editor.core.fchk import read_fchk

        mols = [read_fchk(path, opts)]
    elif suffix in {".molden", ".mold"}:
        from molecule_editor.core.molden import read_molden_all

        mols = read_molden_all(path, opts)
    elif suffix in {".cube", ".cub"}:
        mols = [read_cube_structure(path)]
    elif suffix in {".com", ".gjf"}:
        mols = [read_gaussian_input(path, opts)]
    elif suffix == ".pdb":
        mols = [read_pdb(path, opts)]
    elif suffix == ".mol":
        mols = [read_mol(path, opts)]
    elif suffix == ".sdf":
        mols = read_sdf_all(path, opts)
    elif suffix == ".mol2":
        mols = [read_mol2(path, opts)]
    elif suffix == ".cif":
        mols = read_cif_all(path, opts)
    elif suffix == ".molevia-scene":
        from molecule_editor.crystal.scene_storage import read_crystal_scene

        return apply_loaded_file_editability_policy(path, [read_crystal_scene(path)])
    else:
        raise ValueError(f"未対応の拡張子です: {suffix}")
    from molecule_editor.core.bond_order_inference import apply_auto_bond_order_inference_if_needed

    for mol in mols:
        apply_auto_bond_order_inference_if_needed(mol, mode=opts.auto_bond_order_inference)
    return apply_loaded_file_editability_policy(path, mols)


def _molecule_xyz_comment(mol: Molecule) -> str:
    metadata = getattr(mol, "metadata", {}) or {}
    for key in ("coordinate_title", "display_title"):
        value = metadata.get(key)
        if value is None:
            continue
        text = str(value).strip().replace("\r", " ").replace("\n", " ")
        if text:
            return text
    return str(mol.comment or mol.name or "").strip().replace("\r", " ").replace("\n", " ")


def molecule_to_xyz_text(mol: Molecule) -> str:
    lines = [str(len(mol.atoms)), _molecule_xyz_comment(mol)]
    for atom in mol.atoms:
        lines.append(f"{atom.symbol:<2s} {atom.x:16.8f} {atom.y:16.8f} {atom.z:16.8f}")
    return "\n".join(lines) + "\n"

def update_molecule_from_xyz_text(mol: Molecule, text: str) -> None:
    tmp = Path("__text__.xyz")
    lines = text.splitlines()
    if not lines:
        raise ValueError("座標テキストが空です。")
    try:
        n_atoms = int(lines[0].split()[0])
        start = 2
    except Exception:
        n_atoms = len([l for l in lines if l.strip()])
        start = 0
    _ensure_atom_limit(n_atoms)
    if len(lines) < start + n_atoms:
        raise ValueError("座標行が不足しています。")
    atoms: List[Atom] = []
    for line in lines[start:start + n_atoms]:
        parts = line.split()
        if len(parts) < 4:
            raise ValueError(f"不正な座標行です: {line!r}")
        atoms.append(Atom(normalized_symbol(parts[0]), float(parts[1]), float(parts[2]), float(parts[3])))
    mol.atoms = atoms
    mol.comment = lines[1].strip() if start == 2 and len(lines) > 1 else mol.comment
    from molecule_editor.core.bonds import infer_bonds
    from molecule_editor.core.bond_order_inference import apply_auto_bond_order_inference, mark_inferred_bond_connectivity

    infer_bonds(mol)
    mark_inferred_bond_connectivity(mol, source="coordinate_text")
    apply_auto_bond_order_inference(mol)
    from molecule_editor.core.geometry_stats import mark_molecule_geometry_changed

    mark_molecule_geometry_changed(mol)
    mol.modified = True


def write_xyz(mol: Molecule, path: str) -> None:
    Path(path).write_text(molecule_to_xyz_text(mol), encoding="utf-8")


def write_pdb(mol: Molecule, path: str) -> None:
    lines = []
    for i, atom in enumerate(mol.atoms, start=1):
        lines.append(f"HETATM{i:5d} {atom.symbol:>2s}   MOL     1    {atom.x:8.3f}{atom.y:8.3f}{atom.z:8.3f}  1.00  0.00          {atom.symbol:>2s}")
    lines.append("END")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_mol(mol: Molecule, path: str, sdf: bool = False) -> None:
    try:
        from molecule_editor.core import rdkit_io

        if sdf:
            rdkit_io.write_sdf(mol, path)
        else:
            rdkit_io.write_mol(mol, path, force_v3000=(len(mol.atoms) > 999 or len(mol.bonds) > 999))
        return
    except Exception:
        pass

    lines = [mol.name[:80], "Generated by PySide6 VTK Molecular Editor", "", f"{len(mol.atoms):3d}{len(mol.bonds):3d}  0  0  0  0            999 V2000"]
    for atom in mol.atoms:
        lines.append(f"{atom.x:10.4f}{atom.y:10.4f}{atom.z:10.4f} {atom.symbol:<3s} 0  0  0  0  0  0  0  0  0  0  0  0")
    for bond in mol.bonds:
        lines.append(f"{bond.i + 1:3d}{bond.j + 1:3d}{normalize_bond_order(bond.order):3d}  0  0  0  0")
    lines.append("M  END")
    if sdf:
        lines.append("$$$$")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_gaussian_input(mol: Molecule, path: str) -> None:
    lines = ["%chk=molecule.chk", "#p hf/3-21g", "", mol.name, "", "0 1"]
    for atom in mol.atoms:
        lines.append(f"{atom.symbol:<2s} {atom.x:16.8f} {atom.y:16.8f} {atom.z:16.8f}")
    lines.extend(["", ""])
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def write_cif(mol: Molecule, path: str) -> None:
    lines = ["data_molecule", "_cell_length_a    100.0", "_cell_length_b    100.0", "_cell_length_c    100.0", "_cell_angle_alpha 90", "_cell_angle_beta  90", "_cell_angle_gamma 90", "loop_", "_atom_site_label", "_atom_site_type_symbol", "_atom_site_Cartn_x", "_atom_site_Cartn_y", "_atom_site_Cartn_z"]
    for i, atom in enumerate(mol.atoms, start=1):
        lines.append(f"{atom.symbol}{i} {atom.symbol} {atom.x:.8f} {atom.y:.8f} {atom.z:.8f}")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def save_structure_file(mol: Molecule, path: str) -> None:
    suffix = Path(path).suffix.lower()
    if mol.source_format in {"gaussian_log", "gaussian_fchk"} or suffix in {".log", ".out", ".fchk", ".fch"}:
        raise ValueError("Gaussian log/out/fchkは読み取り専用として扱うため保存できません。名前を付けてXYZ等へ保存してください。")
    if suffix == ".xyz" or not suffix:
        write_xyz(mol, path)
    elif suffix == ".pdb":
        write_pdb(mol, path)
    elif suffix == ".mol":
        write_mol(mol, path, sdf=False)
    elif suffix == ".sdf":
        write_mol(mol, path, sdf=True)
    elif suffix in {".com", ".gjf"}:
        write_gaussian_input(mol, path)
    elif suffix == ".cif":
        write_cif(mol, path)
    else:
        write_xyz(mol, path)


def formula(mol: Molecule) -> str:
    counts = Counter(atom.symbol for atom in mol.atoms)
    ordered: List[str] = []
    for sym in ("C", "H"):
        if sym in counts:
            n = counts.pop(sym)
            ordered.append(f"{sym}{'' if n == 1 else n}")
    for sym in sorted(counts):
        n = counts[sym]
        ordered.append(f"{sym}{'' if n == 1 else n}")
    return "".join(ordered) if ordered else "—"


def molecule_summary_text(mol: Molecule) -> str:
    kind = document_kind_for_molecule(mol)
    lines = [
        f"Name: {mol.name}",
        f"Document: {document_label(kind)}",
        f"Format: {mol.source_format}",
        f"Atoms: {len(mol.atoms)}",
        f"Bonds: {len(mol.bonds)}",
        f"Formula: {formula(mol)}",
        f"Path: {mol.path or '(unsaved)'}",
        f"Read-only: {'yes' if mol.read_only else 'no'}",
    ]

    if mol.metadata.get("overlay_document") or str(mol.source_format).lower() == "overlay":
        lines.append("")
        try:
            from molecule_editor.core.overlay import overlay_report_text

            lines.append(overlay_report_text(mol).rstrip())
        except Exception:
            lines.append("Overlay information: unavailable")

    grrm = mol.metadata.get("grrm17") or {}
    if grrm:
        lines.append("")
        lines.append("GRRM17 information:")
        lines.append(f"  Job: {grrm.get('job_type') or 'GRRM17'}")
        lines.append(f"  Record: {grrm.get('label') or grrm.get('record_kind') or 'Summary'}")
        energy = grrm.get("energy_hartree")
        if energy is not None:
            lines.append(f"  Energy: {float(energy):.12f} Hartree")
        if grrm.get("spin_square") is not None:
            lines.append(f"  Spin(**2): {float(grrm['spin_square']):.8f}")
        if grrm.get("zpve_hartree") is not None:
            lines.append(f"  ZPVE: {float(grrm['zpve_hartree']):.12f} Hartree")
        if grrm.get("connection"):
            lines.append(f"  Connection: {grrm['connection']}")
        if grrm.get("normal_termination"):
            lines.append("  Status: normal termination")

    if mol.metadata.get("latest_energy_hartree") is not None:
        lines.append("")
        lines.append("Gaussian information:")
        lines.append(f"  Latest SCF energy: {mol.metadata['latest_energy_hartree']:.12f} Hartree")
        lines.append(f"  SCF energy count: {len(mol.metadata.get('energies_hartree', []))}")
        dipole = mol.metadata.get("dipole_moment_debye")
        if isinstance(dipole, dict) and dipole.get("total") is not None:
            try:
                lines.append(f"  Dipole moment: {float(dipole.get('total')):.6f} Debye")
            except Exception:
                pass
        charges = mol.metadata.get("mulliken_charges") or []
        if charges:
            lines.append(f"  Atomic charge set: {mol.metadata.get('charge_population_label') or 'Mulliken charges'} ({len(charges)} atoms)")
        if mol.metadata.get("nmr_shieldings"):
            lines.append(f"  NMR shielding records: {len(mol.metadata.get('nmr_shieldings') or [])}")

    fchk = mol.metadata.get("fchk") or {}
    if fchk:
        lines.append("")
        lines.append("Gaussian fchk information:")
        lines.append(f"  Basis functions: {fchk.get('n_basis', 0)}")
        lines.append(f"  Independent functions: {fchk.get('n_independent_functions', 0)}")
        lines.append(f"  Alpha/Beta electrons: {fchk.get('n_alpha_electrons', 0)} / {fchk.get('n_beta_electrons', 0)}")
        lines.append(f"  Charge/Multiplicity: {fchk.get('charge', 0)} / {fchk.get('multiplicity', 1)}")
        total_energy = fchk.get("total_energy_hartree")
        if total_energy is not None:
            lines.append(f"  Total energy: {float(total_energy):.12f} Hartree")
        lines.append(f"  Molecular orbitals: {len(fchk.get('orbitals') or [])}")
        dipole = fchk.get("dipole_moment_debye")
        if isinstance(dipole, dict) and dipole.get("total") is not None:
            try:
                lines.append(f"  Dipole moment: {float(dipole.get('total')):.6f} Debye")
            except Exception:
                pass
        if fchk.get("atomic_charges"):
            lines.append(f"  Atomic charge set: {fchk.get('charge_population_label') or 'atomic charges'} ({len(fchk.get('atomic_charges') or [])} atoms)")
        note = fchk.get("preview_note")
        if note:
            lines.append(f"  Note: {note}")
    orbital_analysis = mol.metadata.get("orbital_analysis")
    if orbital_analysis is not None and not fchk:
        is_lazy_orbital_analysis = bool(getattr(orbital_analysis, "molevia_lazy_dict", False))
        if is_lazy_orbital_analysis and not getattr(orbital_analysis, "is_resolved", False):
            preview = getattr(orbital_analysis, "peek", lambda key, default=None: default)
            lines.append("")
            lines.append("Molecular orbital level information:")
            lines.append(f"  Source: {preview('source_label') or preview('source') or 'Gaussian log/out'}")
            lines.append("  Molecular orbitals: deferred until MO/details view")
            alpha = preview("n_alpha_electrons", 0)
            beta = preview("n_beta_electrons", 0)
            if alpha or beta:
                lines.append(f"  Alpha/Beta electrons: {alpha} / {beta}")
            lines.append("  Note: orbital level parsing is lazy and is not resolved during tree navigation.")
        elif orbital_analysis:
            lines.append("")
            lines.append("Molecular orbital level information:")
            lines.append(f"  Source: {orbital_analysis.get('source_label') or orbital_analysis.get('source', 'unknown')}")
            lines.append(f"  Molecular orbitals: {len(orbital_analysis.get('orbitals') or [])}")
            lines.append(f"  Alpha/Beta electrons: {orbital_analysis.get('n_alpha_electrons', 0)} / {orbital_analysis.get('n_beta_electrons', 0)}")
            if not orbital_analysis.get("has_orbital_coefficients", False):
                lines.append("  Note: orbital coefficients are not available; only levels and energies can be displayed.")
    cube_info = mol.metadata.get("cube") or {}
    if cube_info:
        lines.append("")
        lines.append("Cube information:")
        lines.append(f"  Kind: {cube_info.get('kind', 'scalar')}")
        if cube_info.get("label"):
            lines.append(f"  Label: {cube_info.get('label')}")
        scalar_range = cube_info.get("scalar_range")
        if scalar_range:
            try:
                lines.append(f"  Scalar range: {float(scalar_range[0]):.6g} to {float(scalar_range[1]):.6g}")
            except Exception:
                lines.append(f"  Scalar range: {scalar_range}")
    crystal_summary = mol.metadata.get("crystal_summary") or {}
    if crystal_summary:
        cell = crystal_summary.get("cell") or {}
        meta = crystal_summary.get("metadata") or {}
        lines.append("")
        lines.append("Crystal information:")
        if crystal_summary.get("space_group_name") or crystal_summary.get("space_group_number"):
            sg = str(crystal_summary.get("space_group_name") or "").strip()
            no = crystal_summary.get("space_group_number")
            lines.append(f"  Space group: {sg or '—'}{f' (No. {no})' if no else ''}")
        if cell:
            lines.append(
                "  Cell: "
                f"a={float(cell.get('a', 0.0)):.4f}, b={float(cell.get('b', 0.0)):.4f}, c={float(cell.get('c', 0.0)):.4f} Å; "
                f"α={float(cell.get('alpha', 0.0)):.3f}, β={float(cell.get('beta', 0.0)):.3f}, γ={float(cell.get('gamma', 0.0)):.3f}°"
            )
        lines.append(f"  Asymmetric-unit atoms: {crystal_summary.get('asymmetric_unit_atoms', '—')}")
        lines.append(f"  Symmetry operations: {crystal_summary.get('symmetry_operations', '—')}")
        if crystal_summary.get("geom_bonds") is not None:
            lines.append(f"  CIF geom bonds: {crystal_summary.get('geom_bonds', 0)}")
        if crystal_summary.get("geom_hbonds") is not None:
            lines.append(f"  CIF geom H-bonds: {crystal_summary.get('geom_hbonds', 0)}")
        if meta.get("cif_loader"):
            lines.append(f"  CIF parser: {meta.get('cif_loader')}")
        lines.append(f"  Current view: {mol.metadata.get('crystal_display_label', '—')}")
        lines.append(f"  Display molecules/components: {mol.metadata.get('crystal_component_count', '—')}")
        if meta.get("formula_sum"):
            lines.append(f"  Formula sum: {meta.get('formula_sum')}")
        if meta.get("formula_moiety"):
            lines.append(f"  Formula moiety: {meta.get('formula_moiety')}")
        if meta.get("cell_formula_units_Z"):
            lines.append(f"  Z: {meta.get('cell_formula_units_Z')}")
        if meta.get("r_factor"):
            lines.append(f"  R factor: {meta.get('r_factor')}")
        if meta.get("wR_factor"):
            lines.append(f"  wR factor: {meta.get('wR_factor')}")
        read_warnings = crystal_summary.get("read_warnings") or meta.get("read_warnings") or []
        if read_warnings:
            lines.append("  CIF warnings:")
            for item in list(read_warnings)[:6]:
                if isinstance(item, dict):
                    lines.append(f"    - [{item.get('severity', 'warning')}] {item.get('message', item.get('code', ''))}")
                else:
                    lines.append(f"    - {item}")
            if len(read_warnings) > 6:
                lines.append(f"    - ... {len(read_warnings) - 6} more")
    thresholds = mol.metadata.get("optimization_thresholds") or []
    if thresholds:
        lines.append("  Optimization thresholds:")
        for th in thresholds:
            mark = "OK" if th.get("ok") else "NO"
            lines.append(f"    {th.get('name')}: {th.get('value'):.6g} / {th.get('threshold'):.6g}  {mark}")
    return "\n".join(lines) + "\n"


def parse_cube(path: str, *, dataset_index: int = 0) -> CubeData:
    """Parse one dataset from an orthogonal Gaussian cube file into vtkImageData."""
    with perf_span("core.molecule_io.parse_cube", path=str(path), dataset_index=int(dataset_index)):
        return _parse_cube_impl(path, dataset_index=int(dataset_index))


def _cube_data_from_grid(path: str, header, grid, cube_range: Tuple[float, float]) -> CubeData:
    from molecule_editor.rendering.volume import volume_grid_to_vtk_image

    with perf_span("core.molecule_io.cube_grid_to_vtk_image", path=str(path), dimensions=header.dimensions):
        image = volume_grid_to_vtk_image(grid, scalar_name="orbital")
    return CubeData(path=path, image=image, scalar_range=cube_range, grid=grid)


def _parse_cube_impl(path: str, *, dataset_index: int = 0) -> CubeData:
    from molecule_editor.core.cube_fast import parse_cube_grid_file

    header, grid, cube_range = parse_cube_grid_file(path, dataset_index=int(dataset_index))
    cube = _cube_data_from_grid(path, header, grid, cube_range)
    kind, label, _dataset_id = _cube_dataset_kind_and_label(path, header, int(dataset_index))
    cube.kind = kind
    cube.label = label
    return cube


def _cube_scalar_value(image: vtk.vtkImageData, point_id: int) -> float:
    scalars = image.GetPointData().GetScalars() if image is not None else None
    if scalars is None:
        return 0.0
    try:
        return float(scalars.GetTuple1(point_id))
    except AttributeError:
        return float(scalars.GetValue(point_id))


def write_cube(
    path: str,
    mol: Molecule,
    cube: CubeData,
    *,
    title: str = "Molevia cube",
    comment: str = "Generated by Molevia",
) -> None:
    """Write a Gaussian cube file using the molecule atoms and cube image.

    Molevia internally stores coordinates in Angstrom.  The writer uses the
    Gaussian cube convention of a negative atom count to indicate that the
    origin, grid vectors, and atom coordinates are written in Angstrom.
    """
    if cube is None:
        raise ValueError("保存するCubeデータがありません。")
    image = cube.image
    if image is None and cube.grid is not None:
        from molecule_editor.rendering.volume import volume_grid_to_vtk_image

        image = volume_grid_to_vtk_image(cube.grid, scalar_name=str(cube.kind or "scalar"))
    if image is None:
        raise ValueError("保存するCubeデータがありません。")
    nx, ny, nz = [int(v) for v in image.GetDimensions()]
    if nx <= 0 or ny <= 0 or nz <= 0:
        raise ValueError("Cube格子サイズが不正です。")
    origin = tuple(float(v) for v in image.GetOrigin())
    spacing = tuple(float(v) for v in image.GetSpacing())
    n_atoms = len(mol.atoms) if mol is not None else 0

    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write((title or "Molevia cube").strip()[:240] + "\n")
        f.write((comment or "Generated by Molevia").strip()[:240] + "\n")
        f.write(f"{-n_atoms:5d} {origin[0]:12.6f} {origin[1]:12.6f} {origin[2]:12.6f}\n")
        f.write(f"{nx:5d} {spacing[0]:12.6f} {0.0:12.6f} {0.0:12.6f}\n")
        f.write(f"{ny:5d} {0.0:12.6f} {spacing[1]:12.6f} {0.0:12.6f}\n")
        f.write(f"{nz:5d} {0.0:12.6f} {0.0:12.6f} {spacing[2]:12.6f}\n")
        for atom in (mol.atoms if mol is not None else []):
            z = int(SYMBOL_TO_ATOMIC_NUMBER.get(atom.symbol, 0))
            f.write(f"{z:5d} {float(z):12.6f} {atom.x:12.6f} {atom.y:12.6f} {atom.z:12.6f}\n")

        count = 0
        for ix in range(nx):
            for iy in range(ny):
                for iz in range(nz):
                    point_id = ix + nx * (iy + ny * iz)
                    f.write(f" {_cube_scalar_value(image, point_id):13.5E}")
                    count += 1
                    if count % 6 == 0:
                        f.write("\n")
        if count % 6 != 0:
            f.write("\n")
