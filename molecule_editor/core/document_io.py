from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, List, Sequence

from molecule_editor.core.document_options import DocumentLoadOptions, coerce_load_options
from molecule_editor.core.documents import BaseDocument, make_document
from molecule_editor.core.file_diagnostics import FileDiagnostic, FileLoadError, diagnostic_from_exception
from molecule_editor.core.models import Molecule
from molecule_editor.core.performance import perf_span
from molecule_editor.core.startup_trace import startup_span
from molecule_editor.core.parser_progress import ParserCancelledError, check_parser_cancelled, report_parser_progress


@dataclass(frozen=True)
class DocumentLoadResult:
    """Result object for synchronous and asynchronous structure loading."""

    path: str
    documents: Sequence[BaseDocument] = field(default_factory=tuple)
    error: str = ""
    diagnostics: Sequence[FileDiagnostic] = field(default_factory=tuple)
    cancelled: bool = False

    @property
    def ok(self) -> bool:
        return not self.error

    @property
    def molecules(self) -> List[Molecule]:
        return [doc.molecule for doc in self.documents]

    @property
    def primary_diagnostic(self) -> FileDiagnostic | None:
        return self.diagnostics[0] if self.diagnostics else None


def documents_to_molecules(documents: Iterable[BaseDocument]) -> List[Molecule]:
    with startup_span("document_io.documents_to_molecules"):
        with perf_span("core.document_io.documents_to_molecules"):
            return [doc.molecule for doc in documents]


def read_structure_documents(path: str | Path, options: DocumentLoadOptions | None = None) -> List[BaseDocument]:
    """Read a structure file and return typed document wrappers.

    ``read_structure_file()`` remains the compatibility API for existing code.
    New GUI/controller code should prefer this function so file loaders can
    reason about Molecule/Calculation/Crystal/Overlay documents explicitly.
    """

    opts = coerce_load_options(options)
    with startup_span("document_io.read_structure_documents", path=str(path)):
        with perf_span("core.document_io.read_structure_documents", path=str(path)):
            return _read_structure_documents_impl(path, opts)


def _read_structure_documents_impl(path: str | Path, opts: DocumentLoadOptions) -> List[BaseDocument]:
    # Import the dispatcher only when a file is actually opened.  Importing
    # document_io is part of MainWindow startup and should not pull CIF/FCHK/Cube
    # parser modules into memory.
    from molecule_editor.io.file_dispatcher import read_molecules_for_path

    mols = read_molecules_for_path(str(path), options=opts)
    return [make_document(mol) for mol in mols]


def load_structure_documents(path: str | Path, options: DocumentLoadOptions | None = None) -> DocumentLoadResult:
    """Exception-safe document load helper used by worker threads."""

    path_text = str(path)
    opts = coerce_load_options(options)
    try:
        with startup_span("document_io.load_structure_documents", path=path_text):
            with perf_span("core.document_io.load_structure_documents", path=path_text):
                report_parser_progress(opts, "document_load_start", current=0, total=1, path=path_text, parser="document_io")
                check_parser_cancelled(opts, phase="document_load_start", path=path_text)
                documents = tuple(read_structure_documents(path_text, options=opts))
                report_parser_progress(opts, "document_load_done", current=1, total=1, path=path_text, parser="document_io", document_count=len(documents))
                return DocumentLoadResult(path=path_text, documents=documents)
    except ParserCancelledError:
        return DocumentLoadResult(path=path_text, cancelled=True)
    except FileLoadError as exc:
        return DocumentLoadResult(path=path_text, error=str(exc), diagnostics=(exc.diagnostic,))
    except Exception as exc:  # GUI workers must report errors instead of raising.
        diagnostic = diagnostic_from_exception(path_text, exc, parser="document_io")
        return DocumentLoadResult(path=path_text, error=diagnostic.brief(), diagnostics=(diagnostic,))
