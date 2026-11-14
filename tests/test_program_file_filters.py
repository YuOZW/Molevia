from __future__ import annotations

from molecule_editor.core.documents import DocumentKind, infer_document_kind
from molecule_editor.core.models import Molecule
from molecule_editor.core.program_registry import metadata_program_id, source_format_to_program_id


def test_metadata_program_id_prefers_canonical_registry_key() -> None:
    assert metadata_program_id({"program": "Gaussian"}) == "gaussian"
    assert metadata_program_id({"calculation_overview": {"program": "xTB"}}) == "xtb"
    assert metadata_program_id({"calculation_result": {"program_id": "lammps"}}) == "lammps"


def test_source_format_program_mapping_keeps_gaussian_input_editable() -> None:
    assert source_format_to_program_id("gaussian_log") == "gaussian"
    assert source_format_to_program_id("gaussian_input") == ""
    mol = Molecule("input", "", [], source_format="gaussian_input")
    assert infer_document_kind(mol) == DocumentKind.MOLECULE


def test_calculation_document_inference_uses_program_registry_metadata() -> None:
    mol = Molecule("psi4-output", "", [], metadata={"program_id": "psi4", "calculation_result": {}})
    assert infer_document_kind(mol) == DocumentKind.CALCULATION
