from pathlib import Path

from molecule_editor.core.remote_profiles import RemoteProfile, SchedulerType, load_remote_profiles, save_remote_profiles


def test_remote_profile_normalizes_scheduler_and_program_commands(tmp_path: Path) -> None:
    profile = RemoteProfile(
        name="Gaussian Cluster",
        host="cluster.example.jp",
        user="ozawa",
        scheduler="sbatch",
        program_commands={"Gaussian": "g16 < {input} > {log}"},
        environment_lines=("module load gaussian", ""),
    )
    assert profile.scheduler == SchedulerType.SLURM
    assert profile.ssh_target == "ozawa@cluster.example.jp"
    assert profile.command_for("gaussian") == "g16 < {input} > {log}"
    assert profile.validate_for_program("gaussian") == []

    path = tmp_path / "profiles.json"
    save_remote_profiles([profile], path)
    loaded = load_remote_profiles(path)
    assert loaded[0].name == profile.name
    assert loaded[0].scheduler == SchedulerType.SLURM
    assert loaded[0].command_for("Gaussian") == "g16 < {input} > {log}"


def test_remote_profile_rejects_empty_host_for_remote_program() -> None:
    profile = RemoteProfile(host="", scheduler="pbs")
    issues = profile.validate_for_program("gaussian")
    assert any("host" in issue.lower() for issue in issues)
