from __future__ import annotations

"""Program-neutral remote workflow helpers.

Stage 13 intentionally keeps this layer GUI-free.  It builds a remote package,
stages files through a transport, submits via a scheduler backend, and records a
RemoteJobState.  The same objects are designed for Stage 14's Job Dashboard.
"""

from pathlib import Path
from typing import Iterable

from molecule_editor.core.calculation_input import CalculationInput, Program
from molecule_editor.core.gaussian_input_writer import gaussian_input_text
from molecule_editor.core.program_registry import normalize_program_id, require_program
from molecule_editor.core.remote_jobs import RemoteJobPackage, RemoteJobState, RemoteJobStatus
from molecule_editor.core.remote_paths import RemotePathSet, sanitize_remote_name
from molecule_editor.core.remote_profiles import RemoteProfile
from molecule_editor.core.remote_transport import RemoteTransport
from molecule_editor.core.schedulers import scheduler_for_profile
from molecule_editor.core.schedulers.base import SchedulerStatus


def input_filename_for_program(calc: CalculationInput) -> str:
    pid = normalize_program_id(calc.program.value if isinstance(calc.program, Program) else calc.program)
    safe = sanitize_remote_name(calc.title)
    if pid == "gaussian":
        return f"{safe}.gjf"
    if pid == "xtb":
        return f"{safe}.xyz"
    if pid == "psi4":
        return f"{safe}.dat"
    if pid == "lammps":
        return "in.lammps"
    return f"{safe}.inp"


def input_text_for_calculation(calc: CalculationInput) -> str:
    pid = normalize_program_id(calc.program.value if isinstance(calc.program, Program) else calc.program)
    if pid == "gaussian":
        return gaussian_input_text(calc)
    if pid == "xtb":
        from molecule_editor.core.xtb_input_writer import xyz_text

        return xyz_text(calc)
    if pid == "psi4":
        from molecule_editor.core.psi4_input_writer import psi4_input_text

        return psi4_input_text(calc)
    if pid == "lammps":
        from molecule_editor.core.lammps_input_writer import lammps_input_text

        return lammps_input_text(calc)
    raise NotImplementedError(f"Remote input writer for {pid} is not available.")


def extra_files_for_calculation(calc: CalculationInput) -> dict[str, str]:
    pid = normalize_program_id(calc.program.value if isinstance(calc.program, Program) else calc.program)
    if pid == "xtb":
        from molecule_editor.core.xtb_input_writer import xtb_control_text

        control = xtb_control_text(calc)
        return {f"{sanitize_remote_name(calc.title)}.xcontrol": control} if control.strip() else {}
    if pid == "lammps":
        from molecule_editor.core.lammps_data_writer import lammps_data_text

        data_name = calc.first_step.lammps_options.data_filename
        return {data_name: lammps_data_text(calc)}
    return {}


def build_remote_job_package(calc: CalculationInput, profile: RemoteProfile) -> RemoteJobPackage:
    pid = normalize_program_id(calc.program.value if isinstance(calc.program, Program) else calc.program)
    cap = require_program(pid)
    if not cap.can_run_remote:
        raise ValueError(f"{cap.display_name} is not configured for remote execution.")
    issues = profile.validate_for_program(pid)
    if issues:
        raise ValueError("; ".join(issues))
    job_name = sanitize_remote_name(calc.title)
    input_filename = input_filename_for_program(calc)
    log_filename = f"{job_name}.log"
    paths = RemotePathSet.for_job(
        remote_root=profile.remote_workdir,
        job_name=job_name,
        input_filename=input_filename,
        log_filename=log_filename,
    )
    scheduler = scheduler_for_profile(profile)
    script = scheduler.submit_script(
        profile=profile,
        program_id=pid,
        input_path=paths.input_file,
        log_path=paths.primary_log_file,
        job_name=job_name,
    )
    if pid == "gaussian":
        from molecule_editor.core.gaussian_postprocess import GaussianPostprocessOptions, append_postprocess_to_submit_script, build_gaussian_postprocess_plan

        g = calc.first_step.gaussian_options
        post = GaussianPostprocessOptions(
            run_formchk=bool(g.postprocess_formchk),
            cube_requests=tuple(g.postprocess_cube_requests),
            mo_indices=tuple(g.postprocess_mo_indices),
        )
        if post.needs_postprocess:
            script = append_postprocess_to_submit_script(script, build_gaussian_postprocess_plan(calc, profile, post))
    return RemoteJobPackage(
        job_name=job_name,
        program_id=pid,
        input_filename=input_filename,
        input_text=input_text_for_calculation(calc),
        submit_script_text=script,
        scheduler=profile.scheduler.value,
        remote_paths=paths,
        extra_files=extra_files_for_calculation(calc),
    )


def stage_remote_job(
    package: RemoteJobPackage,
    profile: RemoteProfile,
    transport: RemoteTransport,
    *,
    local_stage_dir: str | Path | None = None,
) -> RemoteJobState:
    state = RemoteJobState(
        job_name=package.job_name,
        program_id=package.program_id,
        profile_name=profile.name,
        scheduler=package.scheduler,
        remote_job_dir=package.remote_paths.remote_job_dir,
        local_stage_dir=str(local_stage_dir or ""),
    )
    if local_stage_dir is not None:
        package.write_local_stage(local_stage_dir)
    transport.mkdir(profile, package.remote_paths.remote_job_dir)
    for filename, text in package.file_payloads().items():
        remote_path = package.remote_paths.remote_job_dir.rstrip("/") + "/" + filename
        result = transport.upload_text(profile, remote_path, text)
        if not result.ok:
            state.transition(RemoteJobStatus.FAILED, result.stderr or result.stdout or f"upload failed: {filename}")
            return state
    state.transition(RemoteJobStatus.STAGED, "remote files staged")
    return state


def submit_remote_job(package: RemoteJobPackage, profile: RemoteProfile, transport: RemoteTransport, state: RemoteJobState | None = None) -> RemoteJobState:
    job_state = state or RemoteJobState(
        job_name=package.job_name,
        program_id=package.program_id,
        profile_name=profile.name,
        scheduler=package.scheduler,
        remote_job_dir=package.remote_paths.remote_job_dir,
    )
    scheduler = scheduler_for_profile(profile)
    result = transport.run(profile, scheduler.submit_command(package.remote_paths.submit_script))
    if not result.ok:
        job_state.transition(RemoteJobStatus.FAILED, result.stderr or result.stdout or "submit failed")
        return job_state
    job_id = scheduler.parse_submit_job_id(result.stdout, result.stderr) or "unknown"
    job_state.mark_submitted(job_id)
    return job_state


def refresh_remote_job_status(profile: RemoteProfile, transport: RemoteTransport, state: RemoteJobState) -> RemoteJobState:
    if not state.remote_job_id:
        state.transition(RemoteJobStatus.FAILED, "remote job id is empty")
        return state
    scheduler = scheduler_for_profile(profile)
    result = transport.run(profile, scheduler.status_command(state.remote_job_id))
    snapshot = scheduler.parse_status(result.stdout, result.stderr)
    mapping = {
        SchedulerStatus.QUEUED: RemoteJobStatus.QUEUED,
        SchedulerStatus.RUNNING: RemoteJobStatus.RUNNING,
        SchedulerStatus.FINISHED: RemoteJobStatus.FINISHED,
        SchedulerStatus.FAILED: RemoteJobStatus.FAILED,
        SchedulerStatus.CANCELLED: RemoteJobStatus.CANCELLED,
    }
    state.transition(mapping.get(snapshot.status, RemoteJobStatus.SUBMITTED), snapshot.message or snapshot.raw.strip())
    return state


def cancel_remote_job(profile: RemoteProfile, transport: RemoteTransport, state: RemoteJobState) -> RemoteJobState:
    state.transition(RemoteJobStatus.CANCEL_REQUESTED, "cancel requested")
    scheduler = scheduler_for_profile(profile)
    result = transport.run(profile, scheduler.cancel_command(state.remote_job_id))
    if result.ok:
        state.transition(RemoteJobStatus.CANCELLED, result.stdout.strip() or "cancel command sent")
    else:
        state.transition(RemoteJobStatus.FAILED, result.stderr or result.stdout or "cancel failed")
    return state


def tail_remote_log(profile: RemoteProfile, transport: RemoteTransport, package: RemoteJobPackage, *, lines: int = 80) -> str:
    scheduler = scheduler_for_profile(profile)
    result = transport.run(profile, scheduler.tail_command(package.remote_paths.primary_log_file, lines=lines))
    return result.stdout if result.ok else result.stderr


def download_remote_results(
    profile: RemoteProfile,
    transport: RemoteTransport,
    state: RemoteJobState,
    *,
    local_dir: str | Path,
    patterns: Iterable[str] | None = None,
) -> list[Path]:
    files = transport.download_glob(profile, state.remote_job_dir, tuple(patterns or profile.result_patterns), local_dir)
    state.mark_downloaded(files)
    return files


def run_mockable_remote_workflow(
    calc: CalculationInput,
    profile: RemoteProfile,
    transport: RemoteTransport,
    *,
    local_stage_dir: str | Path | None = None,
) -> tuple[RemoteJobPackage, RemoteJobState]:
    package = build_remote_job_package(calc, profile)
    state = stage_remote_job(package, profile, transport, local_stage_dir=local_stage_dir)
    if state.status == RemoteJobStatus.STAGED:
        state = submit_remote_job(package, profile, transport, state)
    return package, state


def run_remote_package_workflow(
    package: RemoteJobPackage,
    profile: RemoteProfile,
    transport: RemoteTransport,
    *,
    local_stage_dir: str | Path | None = None,
) -> tuple[RemoteJobPackage, RemoteJobState]:
    """Run stage+submit for an already-built package.

    This is used by Submit Preview when a user edits the submit script before
    dispatching the job.
    """

    state = stage_remote_job(package, profile, transport, local_stage_dir=local_stage_dir)
    if state.status == RemoteJobStatus.STAGED:
        state = submit_remote_job(package, profile, transport, state)
    return package, state
