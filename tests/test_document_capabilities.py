import pytest

from molecule_editor.core.documents import (
    DocumentEditError,
    DocumentKind,
    annotate_document_kind,
    capabilities_for_molecule,
    require_geometry_editable,
)
from molecule_editor.core.models import Atom, Molecule


def _mol(source_format: str = "xyz", *, read_only: bool = False) -> Molecule:
    return Molecule("m", "", [Atom("C", 0.0, 0.0, 0.0)], source_format=source_format, read_only=read_only)


def test_plain_molecule_is_geometry_editable() -> None:
    mol = annotate_document_kind(_mol(), DocumentKind.MOLECULE)
    caps = capabilities_for_molecule(mol)

    assert caps.kind is DocumentKind.MOLECULE
    assert caps.geometry_editable is True
    assert caps.build_tools_enabled is True
    assert caps.quick_clean_enabled is True
    assert caps.calculation_setup_enabled is True
    assert require_geometry_editable(mol).kind is DocumentKind.MOLECULE


@pytest.mark.parametrize(
    ("kind", "source_format"),
    [
        (DocumentKind.CALCULATION, "gaussian_log"),
        (DocumentKind.CRYSTAL, "cif"),
        (DocumentKind.OVERLAY, "overlay"),
    ],
)
def test_non_plain_documents_are_not_geometry_editable(kind: DocumentKind, source_format: str) -> None:
    mol = annotate_document_kind(_mol(source_format), kind)
    caps = capabilities_for_molecule(mol)

    assert caps.kind is kind
    assert caps.geometry_editable is False
    assert caps.build_tools_enabled is False
    assert caps.quick_clean_enabled is False
    with pytest.raises(DocumentEditError):
        require_geometry_editable(mol, "test edit")


def test_read_only_plain_molecule_is_not_geometry_editable() -> None:
    mol = annotate_document_kind(_mol(read_only=True), DocumentKind.MOLECULE)
    caps = capabilities_for_molecule(mol)

    assert caps.kind is DocumentKind.MOLECULE
    assert caps.read_only is True
    assert caps.geometry_editable is False
    with pytest.raises(DocumentEditError):
        require_geometry_editable(mol)
