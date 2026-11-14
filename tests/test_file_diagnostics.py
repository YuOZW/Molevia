from pathlib import Path

from molecule_editor.core.document_io import load_structure_documents
from molecule_editor.core.file_diagnostics import FileDiagnostic, diagnostic_from_exception


def test_diagnostic_from_exception_contains_parser_format_and_message(tmp_path: Path) -> None:
    path = tmp_path / "broken.sdf"
    exc = ValueError("bad counts line")

    diagnostic = diagnostic_from_exception(path, exc, parser="rdkit_io", failed_section="counts", line_number=4)

    assert diagnostic.format == "sdf"
    assert diagnostic.parser == "rdkit_io"
    assert diagnostic.location == "counts: line 4"
    assert "bad counts line" in diagnostic.brief()
    assert diagnostic.as_metadata()["original_exception_type"] == "ValueError"


def test_load_structure_documents_returns_structured_diagnostic_for_failure(tmp_path: Path) -> None:
    path = tmp_path / "unsupported.foo"
    path.write_text("", encoding="utf-8")

    result = load_structure_documents(path)

    assert result.ok is False
    assert result.error
    assert result.primary_diagnostic is not None
    assert result.primary_diagnostic.format == "foo"
