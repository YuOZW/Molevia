from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, List, Sequence

from molecule_editor.core.document_options import DocumentLoadOptions, coerce_load_options
from molecule_editor.core.models import AROMATIC_BOND_ORDER, Atom, Bond, Molecule, normalize_bond_order
from molecule_editor.core.molecule_io import normalized_symbol

try:  # pragma: no cover - exercised through public helpers when RDKit exists.
    from rdkit import Chem
    from rdkit.Chem import rdchem
except Exception:  # pragma: no cover - optional dependency guard.
    Chem = None  # type: ignore[assignment]
    rdchem = None  # type: ignore[assignment]


_MOLEVIA_STEREO_PROP = "MoleviaStereoAnnotations"


def _molevia_stereo_payload_from_molecule(mol: Molecule) -> dict[str, object]:
    metadata = mol.metadata if isinstance(mol.metadata, dict) else {}
    atom_props = metadata.get("atom_properties", [])
    bond_props = metadata.get("bond_properties", [])
    return {
        "schema": 1,
        "atom_properties": atom_props if isinstance(atom_props, list) else [],
        "bond_properties": bond_props if isinstance(bond_props, list) else [],
        "aromatic_display_mode": metadata.get("aromatic_display_mode", ""),
    }


def _merge_molevia_stereo_payload(rd_mol: object, atom_props: list[dict[str, object]], bond_props: list[dict[str, object]]) -> dict[str, object]:
    if not hasattr(rd_mol, "HasProp") or not rd_mol.HasProp(_MOLEVIA_STEREO_PROP):
        return {}
    try:
        payload = json.loads(rd_mol.GetProp(_MOLEVIA_STEREO_PROP))
    except Exception:
        return {}
    if not isinstance(payload, dict):
        return {}
    raw_atoms = payload.get("atom_properties", [])
    if isinstance(raw_atoms, list):
        for idx, props in enumerate(raw_atoms):
            if idx < len(atom_props) and isinstance(props, dict):
                atom_props[idx].update({str(k): v for k, v in props.items()})
    raw_bonds = payload.get("bond_properties", [])
    if isinstance(raw_bonds, list):
        for idx, props in enumerate(raw_bonds):
            if idx < len(bond_props) and isinstance(props, dict):
                bond_props[idx].update({str(k): v for k, v in props.items()})
    extra: dict[str, object] = {}
    mode = payload.get("aromatic_display_mode", "")
    if mode:
        extra["aromatic_display_mode"] = str(mode)
    return extra


class RDKitUnavailableError(RuntimeError):
    pass


def rdkit_available() -> bool:
    return Chem is not None


def _require_rdkit() -> None:
    if Chem is None:
        raise RDKitUnavailableError("RDKit is not available")


def _bond_type_to_order(bond: object) -> int:
    if Chem is None:
        return 1
    btype = bond.GetBondType()
    if btype == Chem.BondType.DOUBLE:
        return 2
    if btype == Chem.BondType.TRIPLE:
        return 3
    if btype == Chem.BondType.AROMATIC or bool(bond.GetIsAromatic()):
        return AROMATIC_BOND_ORDER
    return 1


def _order_to_bond_type(order: int):
    _require_rdkit()
    value = normalize_bond_order(order)
    if value == 2:
        return Chem.BondType.DOUBLE
    if value == 3:
        return Chem.BondType.TRIPLE
    if value == AROMATIC_BOND_ORDER:
        return Chem.BondType.AROMATIC
    return Chem.BondType.SINGLE


def _atom_metadata(atom: object, *, source_format: str, options: DocumentLoadOptions) -> dict[str, object]:
    info: dict[str, object] = {
        "atomic_number": int(atom.GetAtomicNum()),
        "formal_charge": int(atom.GetFormalCharge()),
        "isotope": int(atom.GetIsotope()),
        "radical_electrons": int(atom.GetNumRadicalElectrons()),
        "aromatic": bool(atom.GetIsAromatic()),
    }
    try:
        chiral_tag = atom.GetChiralTag()
        tag_name = str(chiral_tag).split(".")[-1]
        if tag_name and tag_name != "CHI_UNSPECIFIED":
            info["chirality"] = "R" if "CW" in tag_name and "CCW" not in tag_name else "S" if "CCW" in tag_name else tag_name
            info["stereo_label"] = info["chirality"]
        if atom.HasProp("_CIPCode"):
            info["chirality"] = atom.GetProp("_CIPCode")
            info["stereo_label"] = atom.GetProp("_CIPCode")
    except Exception:
        pass
    pdb_info = atom.GetPDBResidueInfo()
    if options.preserve_pdb_residue_info and pdb_info is not None:
        info.update(
            {
                "atom_name": pdb_info.GetName().strip(),
                "residue_name": pdb_info.GetResidueName().strip(),
                "chain_id": pdb_info.GetChainId().strip(),
                "residue_number": int(pdb_info.GetResidueNumber()),
                "insertion_code": pdb_info.GetInsertionCode().strip(),
                "alt_loc": pdb_info.GetAltLoc().strip(),
                "is_hetero_atom": bool(pdb_info.GetIsHeteroAtom()),
            }
        )
    if options.preserve_mol2_atom_types and source_format == "mol2":
        for key in ("_TriposAtomType", "mol2_atom_type", "atom_type"):
            if atom.HasProp(key):
                info["mol2_atom_type"] = atom.GetProp(key)
                break
    return info


def _bond_metadata(bond: object) -> dict[str, object]:
    data: dict[str, object] = {
        "aromatic": bool(bond.GetIsAromatic()),
        "rdkit_bond_type": str(bond.GetBondType()),
        "is_conjugated": bool(bond.GetIsConjugated()),
    }
    try:
        stereo_name = str(bond.GetStereo()).split(".")[-1]
        if stereo_name in {"STEREOE", "STEREOZ"}:
            data["stereo"] = "E" if stereo_name == "STEREOE" else "Z"
    except Exception:
        pass
    return data


def _mol2_atom_types_from_text(path: str | Path) -> list[str]:
    """Return Tripos atom types by atom order when a MOL2 file is available."""

    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    section = ""
    types: list[str] = []
    for line in lines:
        if line.startswith("@<TRIPOS>"):
            section = line.upper().replace("@<TRIPOS>", "").strip()
            continue
        if section != "ATOM" or not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 6:
            types.append(parts[5])
    return types


def molecule_from_rdkit_mol(
    rd_mol: object,
    *,
    name: str,
    path: str,
    source_format: str,
    options: DocumentLoadOptions | None = None,
    extra_metadata: dict[str, object] | None = None,
) -> Molecule:
    """Convert an RDKit Mol into Molevia's lightweight Molecule model."""

    _require_rdkit()
    opts = coerce_load_options(options)
    if rd_mol is None:
        raise ValueError("RDKit did not return a molecule")

    conf = rd_mol.GetConformer() if rd_mol.GetNumConformers() else None
    atoms: list[Atom] = []
    atom_props: list[dict[str, object]] = []
    for idx, rd_atom in enumerate(rd_mol.GetAtoms()):
        symbol = normalized_symbol(rd_atom.GetSymbol())
        if conf is not None:
            pos = conf.GetAtomPosition(idx)
            x, y, z = float(pos.x), float(pos.y), float(pos.z)
        else:
            x = y = z = 0.0
        formal_charge = float(rd_atom.GetFormalCharge())
        atoms.append(Atom(symbol, x, y, z, formal_charge))
        atom_props.append(_atom_metadata(rd_atom, source_format=source_format, options=opts))

    bonds: list[Bond] = []
    bond_props: list[dict[str, object]] = []
    for rd_bond in rd_mol.GetBonds():
        i, j = int(rd_bond.GetBeginAtomIdx()), int(rd_bond.GetEndAtomIdx())
        a, b = sorted((i, j))
        bonds.append(Bond(a, b, _bond_type_to_order(rd_bond)))
        bond_props.append(_bond_metadata(rd_bond))

    props: dict[str, str] = {}
    if opts.preserve_sdf_properties and hasattr(rd_mol, "GetPropNames"):
        for prop_name in rd_mol.GetPropNames(includePrivate=False, includeComputed=False):
            props[str(prop_name)] = rd_mol.GetProp(prop_name)

    metadata: dict[str, object] = {
        "rdkit_reader": True,
        "atom_properties": atom_props,
        "bond_properties": bond_props,
    }
    if bonds and source_format in {"mol", "sdf", "mol2"}:
        metadata["explicit_bond_orders"] = True
        metadata["bond_order_source"] = source_format
    payload_extra = _merge_molevia_stereo_payload(rd_mol, atom_props, bond_props)

    if props:
        metadata["sdf_properties"] = props
    if payload_extra:
        metadata.update(payload_extra)
    if extra_metadata:
        metadata.update(extra_metadata)

    # RDKit's MOL2 parser does not always expose Tripos atom types.  Preserve
    # them from the text block when available.
    if opts.preserve_mol2_atom_types and source_format == "mol2":
        mol2_types = _mol2_atom_types_from_text(path)
        if mol2_types:
            for atom_info, atom_type in zip(atom_props, mol2_types):
                atom_info.setdefault("mol2_atom_type", atom_type)

    mol_name = name or (rd_mol.GetProp("_Name") if rd_mol.HasProp("_Name") else Path(path).name)
    return Molecule(mol_name, str(path), atoms, bonds, source_format=source_format, metadata=metadata)


def read_mol(path: str | Path, options: DocumentLoadOptions | None = None) -> Molecule:
    _require_rdkit()
    rd_mol = Chem.MolFromMolFile(str(path), removeHs=False, sanitize=False, strictParsing=False)
    if rd_mol is None:
        raise ValueError("RDKit MOL reader returned no molecule")
    name = rd_mol.GetProp("_Name") if rd_mol.HasProp("_Name") else Path(path).name
    return molecule_from_rdkit_mol(rd_mol, name=name, path=str(path), source_format="mol", options=options)


def read_sdf_all(path: str | Path, options: DocumentLoadOptions | None = None) -> List[Molecule]:
    _require_rdkit()
    supplier = Chem.SDMolSupplier(str(path), removeHs=False, sanitize=False, strictParsing=False)
    mols: list[Molecule] = []
    for index, rd_mol in enumerate(supplier, start=1):
        if rd_mol is None:
            continue
        name = rd_mol.GetProp("_Name") if rd_mol.HasProp("_Name") and rd_mol.GetProp("_Name").strip() else f"{Path(path).name} molecule {index}"
        mol = molecule_from_rdkit_mol(rd_mol, name=name, path=str(path), source_format="sdf", options=options)
        mol.metadata.update({"tree_kind": "frame", "frame_index": index, "file_path": str(path)})
        mols.append(mol)
    if not mols:
        raise ValueError("RDKit SDF reader returned no molecules")
    return mols


def read_pdb(path: str | Path, options: DocumentLoadOptions | None = None) -> Molecule:
    _require_rdkit()
    rd_mol = Chem.MolFromPDBFile(str(path), removeHs=False, sanitize=False, proximityBonding=True)
    if rd_mol is None:
        raise ValueError("RDKit PDB reader returned no molecule")
    return molecule_from_rdkit_mol(rd_mol, name=Path(path).name, path=str(path), source_format="pdb", options=options)


def read_mol2(path: str | Path, options: DocumentLoadOptions | None = None) -> Molecule:
    _require_rdkit()
    rd_mol = Chem.MolFromMol2File(str(path), removeHs=False, sanitize=False)
    if rd_mol is None:
        raise ValueError("RDKit MOL2 reader returned no molecule")
    name = rd_mol.GetProp("_Name") if rd_mol.HasProp("_Name") else Path(path).name
    return molecule_from_rdkit_mol(rd_mol, name=name, path=str(path), source_format="mol2", options=options)


def _rdkit_mol_from_molecule(mol: Molecule, *, for_sdf: bool = False):
    _require_rdkit()
    rw = Chem.RWMol()
    atom_props: Sequence[dict[str, object]] = mol.metadata.get("atom_properties", []) if isinstance(mol.metadata, dict) else []
    for index, atom in enumerate(mol.atoms):
        rd_atom = Chem.Atom(atom.symbol)
        props = atom_props[index] if index < len(atom_props) and isinstance(atom_props[index], dict) else {}
        formal = props.get("formal_charge", None)
        if formal is None and abs(float(atom.charge) - round(float(atom.charge))) < 1e-6:
            formal = int(round(float(atom.charge)))
        if formal is not None:
            try:
                rd_atom.SetFormalCharge(int(formal))
            except Exception:
                pass
        if props.get("isotope"):
            try:
                rd_atom.SetIsotope(int(props["isotope"]))
            except Exception:
                pass
        if props.get("radical_electrons"):
            try:
                rd_atom.SetNumRadicalElectrons(int(props["radical_electrons"]))
            except Exception:
                pass
        chirality = str(props.get("chirality", props.get("stereo_label", "")) or "").upper()
        try:
            if chirality in {"R", "CW", "CHI_TETRAHEDRAL_CW"}:
                rd_atom.SetChiralTag(Chem.ChiralType.CHI_TETRAHEDRAL_CW)
            elif chirality in {"S", "CCW", "CHI_TETRAHEDRAL_CCW"}:
                rd_atom.SetChiralTag(Chem.ChiralType.CHI_TETRAHEDRAL_CCW)
        except Exception:
            pass
        rw.AddAtom(rd_atom)
    bond_props: Sequence[dict[str, object]] = mol.metadata.get("bond_properties", []) if isinstance(mol.metadata, dict) else []
    for bond_index, bond in enumerate(mol.bonds):
        try:
            rw.AddBond(int(bond.i), int(bond.j), _order_to_bond_type(bond.order))
            props = bond_props[bond_index] if bond_index < len(bond_props) and isinstance(bond_props[bond_index], dict) else {}
            rb = rw.GetBondBetweenAtoms(int(bond.i), int(bond.j))
            if rb is not None and (normalize_bond_order(bond.order) == AROMATIC_BOND_ORDER or props.get("aromatic")):
                rb.SetIsAromatic(True)
            if rb is not None and str(props.get("stereo", "")).upper() in {"E", "Z"}:
                try:
                    rb.SetStereo(Chem.BondStereo.STEREOE if str(props.get("stereo", "")).upper() == "E" else Chem.BondStereo.STEREOZ)
                except Exception:
                    pass
        except Exception:
            # Skip invalid duplicate/out-of-range bonds; the legacy writer does
            # the same implicitly by emitting what the Molecule stores.
            continue
    rd_mol = rw.GetMol()
    rd_mol.SetProp("_Name", mol.name or "Molevia molecule")
    conf = Chem.Conformer(len(mol.atoms))
    for idx, atom in enumerate(mol.atoms):
        conf.SetAtomPosition(idx, (float(atom.x), float(atom.y), float(atom.z)))
    rd_mol.AddConformer(conf, assignId=True)
    if for_sdf:
        sdf_props = mol.metadata.get("sdf_properties", {}) if isinstance(mol.metadata, dict) else {}
        if isinstance(sdf_props, dict):
            for key, value in sdf_props.items():
                rd_mol.SetProp(str(key), str(value))
        try:
            rd_mol.SetProp(_MOLEVIA_STEREO_PROP, json.dumps(_molevia_stereo_payload_from_molecule(mol), ensure_ascii=False, sort_keys=True))
        except Exception:
            pass
    return rd_mol


def write_mol(mol: Molecule, path: str | Path, *, force_v3000: bool = False) -> None:
    _require_rdkit()
    rd_mol = _rdkit_mol_from_molecule(mol)
    Chem.MolToMolFile(rd_mol, str(path), forceV3000=force_v3000)


def write_sdf(mol: Molecule, path: str | Path) -> None:
    _require_rdkit()
    writer = Chem.SDWriter(str(path))
    try:
        # Keep Molevia's explicit aromatic bond order (4) in the SDF.  RDKit's
        # default Kekulization rewrites aromatic bonds as alternating 1/2 and
        # the reader then cannot distinguish that saved aromatic state.
        writer.SetKekulize(False)
        writer.write(_rdkit_mol_from_molecule(mol, for_sdf=True))
    finally:
        writer.close()
