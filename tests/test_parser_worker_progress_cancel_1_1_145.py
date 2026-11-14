from __future__ import annotations

from pathlib import Path

import pytest

from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.parser_progress import ParserCancellationToken, check_parser_cancelled, report_parser_progress


def _mol() -> Molecule:
    return Molecule(name="x", path="x.xyz", atoms=[Atom("H", 0.0, 0.0, 0.0)], source_format="xyz")


def test_document_load_options_accept_parser_progress_and_cancel(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core.document_io import load_structure_documents
    import molecule_editor.io.file_dispatcher as dispatcher

    events: list[dict] = []

    def callback(**payload):  # noqa: ANN001
        events.append(payload)

    def fake_reader(path: str, options: DocumentLoadOptions | None = None):  # noqa: ANN001
        report_parser_progress(options, "fake_parser_midpoint", current=1, total=2, path=path, parser="fake")
        return [_mol()]

    monkeypatch.setattr(dispatcher, "read_molecules_for_path", fake_reader)
    path = tmp_path / "sample.fake"
    path.write_text("fake", encoding="utf-8")
    result = load_structure_documents(path, DocumentLoadOptions(parser_progress_callback=callback))

    assert result.ok
    assert not result.cancelled
    phases = [event["phase"] for event in events]
    assert phases[0] == "document_load_start"
    assert "fake_parser_midpoint" in phases
    assert phases[-1] == "document_load_done"


def test_parser_cancel_token_returns_cancelled_result(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core.document_io import load_structure_documents
    import molecule_editor.io.file_dispatcher as dispatcher

    token = ParserCancellationToken()

    def fake_reader(path: str, options: DocumentLoadOptions | None = None):  # noqa: ANN001
        token.cancel()
        check_parser_cancelled(options, phase="fake_cancel", path=path)
        return [_mol()]

    monkeypatch.setattr(dispatcher, "read_molecules_for_path", fake_reader)
    path = tmp_path / "cancel.fake"
    path.write_text("fake", encoding="utf-8")
    result = load_structure_documents(path, DocumentLoadOptions(parser_cancel_token=token))

    assert result.cancelled
    assert not result.error
    assert result.documents == ()


def test_file_loader_worker_static_contract_for_parser_progress() -> None:
    root = Path(__file__).resolve().parents[1]
    file_loader = (root / "molecule_editor" / "gui" / "file_loader.py").read_text(encoding="utf-8")
    progress = (root / "molecule_editor" / "gui" / "file_loading_progress.py").read_text(encoding="utf-8")
    startup = (root / "molecule_editor" / "gui" / "main_window_startup.py").read_text(encoding="utf-8")

    assert "parserProgressChanged" in file_loader
    assert "document_load_options_from_preferences(" in file_loader
    assert "ParserCancellationToken" in file_loader
    assert "background_progress" in file_loader
    assert "update_file_loading_phase" in progress
    assert "parserProgressChanged.connect(self._on_file_loading_parser_progress)" in startup


def test_parser_modules_emit_named_progress_phases() -> None:
    root = Path(__file__).resolve().parents[1]
    gaussian = (root / "molecule_editor" / "core" / "gaussian_log.py").read_text(encoding="utf-8")
    fchk = (root / "molecule_editor" / "core" / "fchk.py").read_text(encoding="utf-8")
    cif = (root / "molecule_editor" / "crystal" / "cif_reader.py").read_text(encoding="utf-8")
    molecule_io = (root / "molecule_editor" / "core" / "molecule_io.py").read_text(encoding="utf-8")

    assert "gaussian_parse_job" in gaussian
    assert "fchk_parse_fields_start" in fchk
    assert "fchk_read_done" in fchk
    assert "cif_parse_blocks_start" in cif
    assert "cif_block_prepare" in molecule_io


def test_analyzer_reports_parser_worker_progress_phases() -> None:
    root = Path(__file__).resolve().parents[1]
    analyzer = (root / "tools" / "analyze_ux_trace.py").read_text(encoding="utf-8")
    assert "Parser worker progress phases" in analyzer
    assert "background_progress" in analyzer
