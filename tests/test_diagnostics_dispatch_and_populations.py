from __future__ import annotations

from molecule_editor.core.diagnostics import DiagnosticBundle, DiagnosticMessage, diagnostic_from_exception
from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.gaussian.populations import charge_table_from_molecule
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.io.reader_registry import ReaderSpec


def test_diagnostic_message_copy_text_dict_and_bundle_worst_severity() -> None:
    msg = DiagnosticMessage(
        severity="warning",
        user_message="User visible problem",
        developer_detail="developer traceback",
        error_code="file_not_found",
        context={"path": "missing.xyz", "attempt": 2},
    )

    text = msg.copy_text()
    assert "Severity: warning" in text
    assert "Message: User visible problem" in text
    assert "Error code: file_not_found" in text
    assert "attempt: 2" in text
    assert msg.to_dict()["context"] == {"path": "missing.xyz", "attempt": 2}

    bundle = DiagnosticBundle("Load failed", (DiagnosticMessage("info", "FYI"), msg, DiagnosticMessage("critical", "Stop")))
    assert bundle.worst_severity() == "critical"
    assert bundle.copy_text().startswith("# Load failed\n\n")


def test_diagnostic_from_exception_preserves_traceback_and_context() -> None:
    try:
        raise RuntimeError("boom")
    except RuntimeError as exc:
        msg = diagnostic_from_exception(exc, user_message="Failed", context={"job": "demo"})

    assert msg.severity == "error"
    assert msg.user_message == "Failed"
    assert msg.error_code == "RuntimeError"
    assert "RuntimeError: boom" in msg.developer_detail
    assert msg.context == {"job": "demo"}


def test_file_dispatcher_normalizes_reader_results_and_keeps_last_intermediate_frame(monkeypatch) -> None:
    from molecule_editor.io import file_dispatcher

    mol1 = Molecule("step1", "run.log", atoms=[], source_format="log", metadata={"job_type": "optimization"})
    mol2 = Molecule("step2", "run.log", atoms=[], source_format="log", metadata={"job_type": "optimization"})
    calls: list[tuple[str, DocumentLoadOptions]] = []

    def fake_spec(path: str) -> ReaderSpec:
        assert path == "run.log"
        return ReaderSpec((".log",), "unused", "unused")

    def fake_call_reader(spec: ReaderSpec, path: str, options: DocumentLoadOptions):
        calls.append((path, options))
        return [mol1, mol2]

    monkeypatch.setattr(file_dispatcher, "reader_spec_for_path", fake_spec)
    monkeypatch.setattr(file_dispatcher, "_call_reader", fake_call_reader)

    result = file_dispatcher.read_molecules_for_path("run.log", DocumentLoadOptions(read_intermediate_geometries=False))

    assert result == [mol2]
    assert result[0].metadata["document_kind"] == "calculation"
    assert calls[0][1].read_intermediate_geometries is False


def test_file_dispatcher_rejects_unknown_extension(monkeypatch) -> None:
    from molecule_editor.io import file_dispatcher

    monkeypatch.setattr(file_dispatcher, "reader_spec_for_path", lambda path: None)

    try:
        file_dispatcher.read_molecules_for_path("structure.unknown")
    except ValueError as exc:
        assert "未対応の拡張子" in str(exc)
    else:  # pragma: no cover - defensive assertion branch
        raise AssertionError("unknown file extension should be rejected")


def test_gaussian_charge_table_prefers_metadata_then_fchk_then_atom_charge() -> None:
    mol = Molecule(
        "charges",
        "",
        atoms=[Atom("C", 0, 0, 0, 0.4), Atom("O", 1, 0, 0, -0.4), Atom("H", 0, 1, 0, 0.1)],
        metadata={"mulliken_charges": [0.11, -0.22]},
    )

    table = charge_table_from_molecule(mol)
    assert table.title == "Atomic charges"
    assert [column.key for column in table.columns] == ["index", "element", "charge"]
    assert table.rows == (
        {"index": 1, "element": "C", "charge": 0.11},
        {"index": 2, "element": "O", "charge": -0.22},
        {"index": 3, "element": "H", "charge": 0.1},
    )

    fchk_mol = Molecule("fchk", "", atoms=[Atom("N", 0, 0, 0, 0.3)], metadata={"fchk": {"atomic_charges": [-0.5]}})
    assert charge_table_from_molecule(fchk_mol).rows[0]["charge"] == -0.5
