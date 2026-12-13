from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from molecule_editor.core.gaussian_log import read_gaussian_log_all


def _load_suite_module():
    path = Path("tools/profile_startup_suite.py")
    spec = importlib.util.spec_from_file_location("profile_startup_suite_1_2_20", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _titleless_gaussian_log() -> str:
    return """ Entering Gaussian System
 ----------------------------------------------------------------------
 #p hf/sto-3g sp
 ----------------------------------------------------------------------
 Charge = 0 Multiplicity = 1
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          1           0        0.000000    0.000000    0.000000
      2          1           0        0.740000    0.000000    0.000000
 ---------------------------------------------------------------------
 SCF Done:  E(RHF) =  -1.1000000000     A.U. after   8 cycles
 Normal termination of Gaussian
"""


def test_summary_formatter_accepts_none_title() -> None:
    import molecule_editor.core.gaussian_log as gaussian_log

    text = gaussian_log._format_summary_lines(  # noqa: SLF001
        [" #p hf/sto-3g", " SCF Done: E(RHF) = -1.0"],
        title=None,
    )

    assert "#p hf/sto-3g" in text
    assert "SCF Done" in text


def test_gaussian_reader_accepts_missing_title_from_header_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import molecule_editor.core.gaussian_log as gaussian_log

    path = tmp_path / "titleless.log"
    path.write_text(_titleless_gaussian_log(), encoding="utf-8")
    original = gaussian_log._gaussian_header_offset_index  # noqa: SLF001

    def return_none_title(lines, start, end):  # noqa: ANN001, ANN202
        result = original(lines, start, end)
        result["title"] = None
        return result

    monkeypatch.setattr(gaussian_log, "_gaussian_header_offset_index", return_none_title)
    molecules = read_gaussian_log_all(str(path))

    assert len(molecules) == 1
    metadata = molecules[0].metadata
    assert metadata["job_title"] == ""
    assert metadata["job_display_title"].endswith("job 1")
    assert metadata["latest_energy_hartree"] == pytest.approx(-1.1)


@pytest.mark.parametrize("filename", ["major-cis_EQ.out", "QP_minor_TS_energy.out"])
def test_reported_gaussian_files_load_when_available(filename: str) -> None:
    root = Path(__file__).resolve().parents[1]
    candidates = (
        root / "test_calculation_logs" / filename,
        root / "sample_project" / "gaussian_output" / filename,
    )
    path = next((candidate for candidate in candidates if candidate.is_file()), None)
    if path is None:
        pytest.skip(f"Optional Gaussian output missing from both local data directories: {filename}")

    molecules = read_gaussian_log_all(str(path))

    assert molecules
    assert all(isinstance(mol.metadata.get("job_title", ""), str) for mol in molecules)


def test_profile_suite_preserves_full_failure_context(tmp_path: Path) -> None:
    suite = _load_suite_module()
    traceback_text = "Traceback (most recent call last):\n  File 'reader.py', line 7\nAttributeError: boom"
    data = {
        "available": False,
        "child_return_code": 0,
        "error": {
            "type": "AttributeError",
            "message": "boom",
            "traceback": traceback_text,
            "reader_name": "gaussian",
            "input_path": "sample.out",
            "last_started_span": "gaussian.parse_jobs",
            "last_finished_span": "gaussian.job_index",
            "exception_span": "file_dispatcher.reader_call",
        },
        "milestones_seconds": {},
        "durations_seconds": {},
        "startup_trace": {"span_summary": {}, "events": []},
    }
    metrics = suite.extract_run_metrics(data)
    assert metrics["error_traceback"] == traceback_text
    assert metrics["error_reader_name"] == "gaussian"
    assert metrics["error_input_path"] == "sample.out"
    assert metrics["error_exception_span"] == "file_dispatcher.reader_call"

    aggregate = suite.aggregate_case(
        {
            "id": "failure",
            "label": "Failure",
            "category": "gaussian",
            "scenario": "startup_open",
            "paths": ["sample.out"],
        },
        [{"run_index": 1, "metrics": metrics}],
    )
    error = aggregate["errors"][0]
    assert error["traceback"] == traceback_text
    assert error["last_started_span"] == "gaussian.parse_jobs"

    suite.write_summary_files(
        tmp_path,
        suite_metadata={
            "generated_at_local": "2026-07-12 09:00:00",
            "project_root": str(tmp_path),
            "preset": "test",
            "repetitions": 1,
            "detailed_trace": True,
            "offscreen": True,
        },
        aggregates=[aggregate],
        run_records=[],
    )
    markdown = (tmp_path / "suite_summary.md").read_text(encoding="utf-8")
    assert "reader=gaussian" in markdown
    assert "exception span=file_dispatcher.reader_call" in markdown
    assert traceback_text in markdown
    summary = json.loads((tmp_path / "suite_summary.json").read_text(encoding="utf-8"))
    assert summary["cases"][0]["errors"][0]["traceback"] == traceback_text
