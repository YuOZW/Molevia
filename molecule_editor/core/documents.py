from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path, PureWindowsPath
from typing import Any, Dict, List, Optional, Sequence

from molecule_editor.core.models import Atom, Bond, Molecule


DOCUMENT_KIND_KEY = "document_kind"
DOCUMENT_READ_ONLY_REASON_KEY = "document_read_only_reason"
DOCUMENT_ID_KEY = "document_id"
DOCUMENT_LABEL_KEY = "document_label"
DOCUMENT_SOURCE_PATH_KEY = "document_source_path"


class DocumentKind(str, Enum):
    """Stable high-level document categories used by the GUI state machine.

    Molevia still stores loaded structures as ``Molecule`` objects for backward
    compatibility.  The document kind is a light-weight layer above that model
    so later GaussView/Chemcraft/Mercury features can be added without mixing
    normal molecular editing, calculation-result viewing, crystal viewing, and
    overlay/comparison workflows.
    """

    MOLECULE = "molecule"
    CALCULATION = "calculation"
    CRYSTAL = "crystal"
    OVERLAY = "overlay"


@dataclass(frozen=True)
class DocumentCapabilities:
    kind: DocumentKind
    has_molecule: bool
    read_only: bool
    geometry_editable: bool
    build_tools_enabled: bool
    coordinate_text_editable: bool
    quick_clean_enabled: bool
    calculation_setup_enabled: bool
    orbital_analysis_enabled: bool
    can_save_in_place: bool
    can_save_as: bool
    crystal_tools_enabled: bool
    overlay_tools_enabled: bool


@dataclass
class BaseDocument:
    """Light-weight document wrapper used as a future extension point.

    The first stabilization stage deliberately keeps the existing ``Molecule``
    lists and GUI code intact.  These wrappers make the document model explicit
    without forcing a risky migration of every call site at once.
    """

    molecule: Molecule
    kind: DocumentKind
    title: str = ""
    source_path: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.title:
            self.title = self.molecule.name
        if not self.source_path:
            self.source_path = self.molecule.path
        self.molecule.metadata.setdefault(DOCUMENT_LABEL_KEY, self.title)
        if self.source_path:
            self.molecule.metadata.setdefault(DOCUMENT_SOURCE_PATH_KEY, self.source_path)
        self.molecule.metadata.update({k: v for k, v in self.metadata.items() if v is not None})
        annotate_document_kind(self.molecule, self.kind)

    @property
    def capabilities(self) -> DocumentCapabilities:
        return capabilities_for_molecule(self.molecule)


@dataclass
class MoleculeDocument(BaseDocument):
    kind: DocumentKind = DocumentKind.MOLECULE


@dataclass
class CalculationDocument(BaseDocument):
    kind: DocumentKind = DocumentKind.CALCULATION
    calculation_sections: List[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.calculation_sections:
            self.molecule.metadata.setdefault("calculation_sections", list(self.calculation_sections))


@dataclass
class CrystalDocument(BaseDocument):
    kind: DocumentKind = DocumentKind.CRYSTAL
    data_block: str = ""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.data_block:
            self.molecule.metadata.setdefault("cif_data_block_name", self.data_block)


@dataclass
class OverlayDocument(BaseDocument):
    kind: DocumentKind = DocumentKind.OVERLAY
    structure_names: List[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.structure_names:
            self.molecule.metadata.setdefault("overlay_structure_names", list(self.structure_names))


def _normalize_kind(value: object) -> Optional[DocumentKind]:
    if isinstance(value, DocumentKind):
        return value
    if value is None:
        return None
    text = str(value).strip().lower()
    for kind in DocumentKind:
        if text == kind.value:
            return kind
    # Historical compatibility keys.  Older development ZIPs used implicit
    # source_format/metadata flags only.
    if text in {"gaussian", "job", "result", "results"}:
        return DocumentKind.CALCULATION
    if text in {"cif", "crystal_view"}:
        return DocumentKind.CRYSTAL
    return None


def infer_document_kind(mol: Optional[Molecule]) -> Optional[DocumentKind]:
    if mol is None:
        return None
    explicit = _normalize_kind(mol.metadata.get(DOCUMENT_KIND_KEY))
    if explicit is not None:
        return explicit
    source_format = str(getattr(mol, "source_format", "") or "").lower()
    metadata = mol.metadata or {}
    if metadata.get("crystal_view") or source_format == "cif":
        return DocumentKind.CRYSTAL
    if metadata.get("overlay_document") or source_format == "overlay":
        return DocumentKind.OVERLAY
    from molecule_editor.core.program_registry import calculation_source_formats, metadata_program_id, source_format_to_program_id

    if (
        source_format in calculation_source_formats()
        or bool(source_format_to_program_id(source_format))
        or bool(metadata_program_id(metadata))
        or metadata.get("job_type")
        or metadata.get("fchk")
        or metadata.get("calculation_result")
    ):
        return DocumentKind.CALCULATION
    return DocumentKind.MOLECULE


def annotate_document_kind(mol: Molecule, kind: Optional[DocumentKind | str] = None) -> Molecule:
    resolved = _normalize_kind(kind) or infer_document_kind(mol) or DocumentKind.MOLECULE
    mol.metadata[DOCUMENT_KIND_KEY] = resolved.value
    if resolved == DocumentKind.CRYSTAL:
        mol.metadata.setdefault(DOCUMENT_READ_ONLY_REASON_KEY, "crystal")
        mol.read_only = True
    elif resolved == DocumentKind.CALCULATION:
        mol.metadata.setdefault(DOCUMENT_READ_ONLY_REASON_KEY, "calculation")
        from molecule_editor.core.program_registry import metadata_program_id, source_format_to_program_id

        pid = metadata_program_id(mol.metadata) or source_format_to_program_id(getattr(mol, "source_format", ""))
        if pid:
            mol.metadata.setdefault("program_id", pid)
        # Calculation-result documents are always immutable views.  Editable
        # geometry must be created explicitly via clone_as_editable_molecule().
        mol.read_only = True
    elif resolved == DocumentKind.OVERLAY:
        mol.metadata.setdefault(DOCUMENT_READ_ONLY_REASON_KEY, "overlay")
    else:
        # Do not force read_only=False here because an extracted/temporary
        # molecule may intentionally be locked by another workflow.  Likewise,
        # preserve a read-only reason for ordinary-molecule document views such
        # as multi-frame XYZ/SDF records that are locked by file-level policy.
        if not bool(getattr(mol, "read_only", False)):
            mol.metadata.pop(DOCUMENT_READ_ONLY_REASON_KEY, None)
    return mol


def apply_loaded_file_editability_policy(path: str | Path, mols: Sequence[Molecule]) -> list[Molecule]:
    """Apply Molevia's file-level geometry editability policy after parsing.

    Parser functions intentionally keep their return values close to the file
    format.  The user-visible document policy is applied at loader boundaries:

    * calculation outputs and crystal files are immutable document views;
    * Gaussian/other calculation input files are ordinary editable molecules;
    * single-structure molecule files are editable;
    * multi-structure XYZ/SDF files are locked so individual frames/records are
      not accidentally edited in place.  Users can still create an explicit
      editable copy from the tree context menu.
    """

    suffix = Path(path).suffix.lower()
    result = [annotate_document_kind(mol) for mol in mols]

    if suffix in {".xyz", ".sdf"} and len(result) > 1:
        for mol in result:
            mol.read_only = True
            mol.metadata[DOCUMENT_READ_ONLY_REASON_KEY] = "multi_structure"
            mol.metadata.setdefault("multi_structure_document", True)
            mol.metadata.setdefault("multi_structure_count", len(result))
    elif suffix in {".gjf", ".com", ".xyz", ".mol", ".pdb", ".mol2"} and len(result) == 1:
        # These are normal single-structure editable inputs unless a lower-level
        # parser explicitly identified them as a non-molecule document.
        mol = result[0]
        if document_kind_for_molecule(mol) == DocumentKind.MOLECULE and not mol.metadata.get("editable_copy"):
            mol.read_only = False
            mol.metadata.pop(DOCUMENT_READ_ONLY_REASON_KEY, None)
    return result



_INVALID_EDITABLE_NAME_CHARS = '<>:"/\\|?*'
_EDITABLE_COPY_NAME_LIMIT = 180


def _editable_copy_source_path(mol: Molecule) -> str:
    metadata = mol.metadata or {}
    for value in (
        metadata.get(DOCUMENT_SOURCE_PATH_KEY),
        metadata.get("editable_copy_of_source_path"),
        metadata.get("source_path"),
        metadata.get("file_path"),
        getattr(mol, "path", ""),
    ):
        text = str(value or "").strip()
        if text:
            return text
    return ""


def _path_stem_portable(path_text: str) -> str:
    text = str(path_text or "").strip()
    if not text:
        return ""
    # pathlib on POSIX treats Windows backslashes as ordinary characters, so
    # select the Windows parser when the provenance looks Windows-native.
    if "\\" in text or (len(text) >= 2 and text[1] == ":"):
        return PureWindowsPath(text).stem
    return Path(text).stem


def _editable_copy_structure_label(mol: Molecule) -> str:
    metadata = mol.metadata or {}
    for key, prefix in (
        ("trajectory_frame_index", "Frame"),
        ("frame_index", "Frame"),
        ("optimization_step", "Step"),
        ("irc_step", "IRC"),
        ("scan_step", "Scan"),
    ):
        value = metadata.get(key)
        if value not in (None, ""):
            try:
                return f"{prefix} {int(value)}"
            except (TypeError, ValueError):
                return f"{prefix} {value}"
    for key in (
        "editable_copy_of_display_label",
        "cif_data_block_name",
        "coordinate_title",
        "display_title",
        "job_display_title",
    ):
        value = str(metadata.get(key) or "").strip()
        if value:
            return value
    return str(getattr(mol, "name", "") or "").strip()


def _sanitize_editable_copy_name(text: str, *, limit: int = _EDITABLE_COPY_NAME_LIMIT) -> str:
    cleaned = "".join("_" if ch in _INVALID_EDITABLE_NAME_CHARS or ord(ch) < 32 else ch for ch in str(text or ""))
    cleaned = " ".join(cleaned.split()).strip(" .") or "structure"
    if len(cleaned) <= limit:
        return cleaned
    suffix = " - 編集用.xyz" if cleaned.endswith(" - 編集用.xyz") else ""
    keep = max(1, limit - len(suffix))
    return cleaned[:keep].rstrip(" .-") + suffix


def editable_copy_display_name(mol: Molecule, *, name_suffix: str = "編集用") -> str:
    """Build a provenance-aware, filesystem-safe editable-copy filename."""
    source_path = _editable_copy_source_path(mol)
    source_stem = _path_stem_portable(source_path)
    current_name = str(getattr(mol, "name", "") or "structure").strip() or "structure"
    current_stem = _path_stem_portable(current_name) or current_name
    label = _editable_copy_structure_label(mol).strip()

    base = source_stem or current_stem or "structure"
    comparable = lambda value: " ".join(str(value or "").lower().replace(".xyz", "").split())
    parts = [base]
    if label and comparable(label) not in {comparable(base), comparable(current_name), comparable(source_path)}:
        parts.append(label)
    return _sanitize_editable_copy_name(" - ".join(parts + [name_suffix]) + ".xyz")


def clone_as_editable_molecule(mol: Molecule, *, name_suffix: str = "編集用") -> Molecule:
    """Return a plain, editable geometry copy of a read-only/document view.

    Calculation logs and CIF files are intentionally kept locked after import.
    This helper provides the explicit escape hatch used by the tree context menu:
    copy only atoms/bonds/coordinates into a new ordinary molecule, keep a small
    provenance marker, and do not carry calculation/crystal analysis metadata
    that would make the clone behave like its source document.
    """

    source_kind = document_kind_for_molecule(mol) or DocumentKind.MOLECULE
    atoms = [Atom(a.symbol, float(a.x), float(a.y), float(a.z), float(getattr(a, "charge", 0.0))) for a in mol.atoms]
    bonds = [Bond(int(b.i), int(b.j), int(b.order)) for b in mol.bonds]
    base_name = str(getattr(mol, "name", "") or "structure").strip() or "structure"
    source_path = _editable_copy_source_path(mol)
    display_label = _editable_copy_structure_label(mol)
    clone = Molecule(
        name=editable_copy_display_name(mol, name_suffix=name_suffix),
        path="",
        atoms=atoms,
        bonds=bonds,
        source_format="xyz",
        comment=f"editable copy from {document_label(source_kind)}",
        read_only=False,
        modified=True,
        metadata={
            "editable_copy": True,
            "editable_copy_of_document_kind": source_kind.value,
            "editable_copy_of_name": base_name,
            "editable_copy_of_display_label": display_label,
        },
    )
    if source_path:
        clone.metadata["editable_copy_of_source_path"] = source_path
    annotate_document_kind(clone, DocumentKind.MOLECULE)
    clone.read_only = False
    clone.metadata.pop(DOCUMENT_READ_ONLY_REASON_KEY, None)
    return clone

def make_document(mol: Molecule, kind: Optional[DocumentKind | str] = None) -> BaseDocument:
    """Return a typed document wrapper without changing existing storage.

    This helper is intentionally side-effect-light: it annotates the molecule
    with the resolved kind and returns a wrapper that future code can migrate to
    gradually.  Existing callers may continue to work directly with Molecule.
    """

    resolved = _normalize_kind(kind) or infer_document_kind(mol) or DocumentKind.MOLECULE
    if resolved == DocumentKind.CRYSTAL:
        return CrystalDocument(mol)
    if resolved == DocumentKind.CALCULATION:
        return CalculationDocument(mol)
    if resolved == DocumentKind.OVERLAY:
        return OverlayDocument(mol)
    return MoleculeDocument(mol)


def document_kind_for_molecule(mol: Optional[Molecule]) -> Optional[DocumentKind]:
    return infer_document_kind(mol)


def is_crystal_document(mol: Optional[Molecule]) -> bool:
    return document_kind_for_molecule(mol) == DocumentKind.CRYSTAL


def is_calculation_document(mol: Optional[Molecule]) -> bool:
    return document_kind_for_molecule(mol) == DocumentKind.CALCULATION


def is_overlay_document(mol: Optional[Molecule]) -> bool:
    return document_kind_for_molecule(mol) == DocumentKind.OVERLAY


def is_plain_molecule_document(mol: Optional[Molecule]) -> bool:
    return document_kind_for_molecule(mol) == DocumentKind.MOLECULE


def capabilities_for_molecule(mol: Optional[Molecule]) -> DocumentCapabilities:
    kind = document_kind_for_molecule(mol) or DocumentKind.MOLECULE
    has_molecule = mol is not None
    read_only = bool(mol and mol.read_only)
    is_crystal = kind == DocumentKind.CRYSTAL
    is_calculation = kind == DocumentKind.CALCULATION
    is_overlay = kind == DocumentKind.OVERLAY

    geometry_editable = has_molecule and not read_only and not is_crystal and not is_calculation and not is_overlay
    build_tools_enabled = geometry_editable
    quick_clean_enabled = geometry_editable
    calculation_setup_enabled = geometry_editable
    coordinate_text_editable = geometry_editable
    orbital_analysis_enabled = has_molecule and not is_crystal and not is_overlay
    can_save_in_place = has_molecule and not read_only and not is_calculation and not is_crystal
    can_save_as = has_molecule

    return DocumentCapabilities(
        kind=kind,
        has_molecule=has_molecule,
        read_only=read_only,
        geometry_editable=geometry_editable,
        build_tools_enabled=build_tools_enabled,
        coordinate_text_editable=coordinate_text_editable,
        quick_clean_enabled=quick_clean_enabled,
        calculation_setup_enabled=calculation_setup_enabled,
        orbital_analysis_enabled=orbital_analysis_enabled,
        can_save_in_place=can_save_in_place,
        can_save_as=can_save_as,
        crystal_tools_enabled=has_molecule and is_crystal,
        overlay_tools_enabled=has_molecule and is_overlay,
    )


def document_label(kind: Optional[DocumentKind]) -> str:
    if kind == DocumentKind.CRYSTAL:
        return "CrystalDocument"
    if kind == DocumentKind.CALCULATION:
        return "CalculationDocument"
    if kind == DocumentKind.OVERLAY:
        return "OverlayDocument"
    return "MoleculeDocument"


class DocumentEditError(RuntimeError):
    """Raised when a geometry-editing operation is requested for a locked document."""


def require_geometry_editable(mol: Optional[Molecule], operation: str = "geometry edit") -> DocumentCapabilities:
    """Return capabilities when ``mol`` may be edited, otherwise raise.

    GUI code should still disable actions proactively with
    :func:`capabilities_for_molecule`.  This guard is a second line of defence
    for controller/core entry points that can be called programmatically.
    """

    caps = capabilities_for_molecule(mol)
    if not caps.geometry_editable:
        kind = document_label(caps.kind)
        detail = f"{operation}: " if operation else ""
        raise DocumentEditError(f"{detail}{kind} is not geometry-editable")
    return caps
