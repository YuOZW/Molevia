from pathlib import Path

from molecule_editor.core.remote_profiles import RemoteProfile
from molecule_editor.core.remote_transport import MockRemoteTransport, RemoteCommandResult


def test_mock_remote_transport_upload_run_download(tmp_path: Path) -> None:
    profile = RemoteProfile(host="cluster")
    transport = MockRemoteTransport()
    transport.mkdir(profile, "/work/job")
    transport.upload_text(profile, "/work/job/input.gjf", "# test\n")
    assert transport.files["/work/job/input.gjf"] == "# test\n"

    result = transport.run(profile, ("sbatch", "/work/job/submit.sh"))
    assert result.ok
    assert "Submitted batch job" in result.stdout

    downloaded = transport.download_glob(profile, "/work/job", ("*.gjf",), tmp_path)
    assert (tmp_path / "input.gjf") in downloaded
    assert (tmp_path / "input.gjf").read_text(encoding="utf-8") == "# test\n"


def test_mock_remote_transport_custom_command_output() -> None:
    profile = RemoteProfile(host="cluster")
    transport = MockRemoteTransport(command_outputs={"squeue -h -j 1 -o %T": RemoteCommandResult(("squeue",), 0, "COMPLETED\n", "")})
    result = transport.run(profile, ("squeue", "-h", "-j", "1", "-o", "%T"))
    assert result.stdout == "COMPLETED\n"
