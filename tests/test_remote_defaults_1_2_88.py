from __future__ import annotations

from molecule_editor.core.preferences import RemoteDefaultPreferences
from molecule_editor.core.remote_profiles import SchedulerType
from molecule_editor.core.job_dashboard_integration import built_in_scheduler_profiles


def test_builtin_remote_profiles_use_preferences_as_new_job_defaults() -> None:
    defaults = RemoteDefaultPreferences(
        scheduler="pbs",
        queue="workq",
        walltime="02:30:00",
        ncores=12,
        memory="24GB",
    )
    profiles = built_in_scheduler_profiles(defaults=defaults)
    pbs = next(profile for profile in profiles if profile.scheduler is SchedulerType.PBS)
    slurm = next(profile for profile in profiles if profile.scheduler is SchedulerType.SLURM)

    assert pbs.queue == "workq"
    assert pbs.walltime == "02:30:00"
    assert pbs.cores == 12
    assert pbs.memory_gb == 24
    assert slurm.partition == "workq"


def test_existing_remote_profile_contract_is_not_mutated_by_defaults() -> None:
    source = __import__("pathlib").Path("molecule_editor/gui/calculation_setup/execution_controller.py").read_text(encoding="utf-8")
    assert "built_in_scheduler_profiles(defaults=" in source
    assert "replace(profile" not in source
