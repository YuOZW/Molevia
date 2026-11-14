from pathlib import Path

from molecule_editor.core.calculation_jobs import CalculationJobState, CalculationJobStatus


def test_calculation_job_state_records_successful_run(tmp_path: Path) -> None:
    state = CalculationJobState()
    input_path = tmp_path / "job.xyz"
    log_path = tmp_path / "job.log"

    state.mark_input_saved(program="xTB", work_dir=tmp_path, input_paths=[input_path])
    assert state.status is CalculationJobStatus.INPUT_SAVED
    assert state.input_paths == [str(input_path)]

    state.start(
        program="xTB",
        work_dir=tmp_path,
        executable="xtb",
        command="xtb job.xyz --opt",
        log_path=log_path,
        input_paths=[input_path],
    )
    assert state.is_running is True
    assert state.started_at is not None
    assert "実行中" in state.summary()

    state.finish(exit_code=0, exit_status="NormalExit", result_files=[log_path])
    assert state.status is CalculationJobStatus.FINISHED
    assert state.is_terminal is True
    assert state.result_files == [str(log_path)]
    assert "exit code 0" in state.summary()


def test_calculation_job_state_records_failures_and_stop_requests(tmp_path: Path) -> None:
    state = CalculationJobState()

    state.mark_executable_missing(program="Gaussian", message="g16 not found")
    assert state.status is CalculationJobStatus.EXECUTABLE_MISSING
    assert state.is_terminal is True
    assert "g16 not found" in state.summary()

    state.start(program="Gaussian", work_dir=tmp_path, executable="g16", command="g16 in.gjf", log_path=tmp_path / "out.log")
    state.request_stop()
    assert state.status is CalculationJobStatus.STOPPING

    state.finish(exit_code=1, exit_status="CrashExit")
    assert state.status is CalculationJobStatus.FAILED
    assert state.exit_code == 1

    state.error("process failed to start")
    assert state.status is CalculationJobStatus.ERROR
    assert state.error_message == "process failed to start"
