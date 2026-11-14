from __future__ import annotations

"""Remote transport abstraction for Stage 13.

The subprocess implementation shells out to OpenSSH/scp, while MockRemoteTransport
keeps all state in memory for unit tests and future GUI tests.
"""

from dataclasses import dataclass, field
from pathlib import Path
import subprocess
from typing import Mapping, Protocol

from molecule_editor.core.remote_paths import shell_quote
from molecule_editor.core.remote_profiles import RemoteProfile


@dataclass(frozen=True)
class RemoteCommandResult:
    command: tuple[str, ...]
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0


class RemoteTransport(Protocol):
    def run(self, profile: RemoteProfile, command: tuple[str, ...] | str) -> RemoteCommandResult: ...
    def mkdir(self, profile: RemoteProfile, remote_dir: str) -> RemoteCommandResult: ...
    def upload_text(self, profile: RemoteProfile, remote_path: str, text: str) -> RemoteCommandResult: ...
    def download_glob(self, profile: RemoteProfile, remote_dir: str, patterns: tuple[str, ...], local_dir: str | Path) -> list[Path]: ...


class SubprocessSshTransport:
    """OpenSSH/scp based transport.

    This is intentionally simple and does not store credentials.  Users should
    configure SSH keys/agent in the OS.  Unit tests should use MockRemoteTransport.
    """

    def _ssh_prefix(self, profile: RemoteProfile) -> list[str]:
        cmd = ["ssh"]
        if profile.port and int(profile.port) != 22:
            cmd.extend(["-p", str(profile.port)])
        cmd.append(profile.ssh_target)
        return cmd

    def run(self, profile: RemoteProfile, command: tuple[str, ...] | str) -> RemoteCommandResult:
        if isinstance(command, tuple):
            remote = " ".join(shell_quote(part) for part in command)
        else:
            remote = command
        cmd = [*self._ssh_prefix(profile), remote]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
        return RemoteCommandResult(tuple(cmd), proc.returncode, proc.stdout, proc.stderr)

    def mkdir(self, profile: RemoteProfile, remote_dir: str) -> RemoteCommandResult:
        return self.run(profile, f"mkdir -p {shell_quote(remote_dir)}")

    def upload_text(self, profile: RemoteProfile, remote_path: str, text: str) -> RemoteCommandResult:
        # Use ssh + cat to avoid requiring rsync or sftp subsystems.
        cmd = [*self._ssh_prefix(profile), f"cat > {shell_quote(remote_path)}"]
        proc = subprocess.run(cmd, input=text, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
        return RemoteCommandResult(tuple(cmd), proc.returncode, proc.stdout, proc.stderr)

    def download_glob(self, profile: RemoteProfile, remote_dir: str, patterns: tuple[str, ...], local_dir: str | Path) -> list[Path]:
        out = Path(local_dir)
        out.mkdir(parents=True, exist_ok=True)
        copied: list[Path] = []
        for pattern in patterns:
            remote_spec = f"{profile.ssh_target}:{remote_dir.rstrip('/')}/{pattern}"
            cmd = ["scp"]
            if profile.port and int(profile.port) != 22:
                cmd.extend(["-P", str(profile.port)])
            cmd.extend([remote_spec, str(out)])
            subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
            # We cannot know which globs matched without shelling out again; return current files.
        copied.extend(p for p in out.iterdir() if p.is_file())
        return copied


@dataclass
class MockRemoteTransport:
    files: dict[str, str] = field(default_factory=dict)
    command_outputs: dict[str, RemoteCommandResult] = field(default_factory=dict)
    commands: list[tuple[str, ...] | str] = field(default_factory=list)

    def run(self, profile: RemoteProfile, command: tuple[str, ...] | str) -> RemoteCommandResult:
        self.commands.append(command)
        key = " ".join(command) if isinstance(command, tuple) else command
        if key in self.command_outputs:
            return self.command_outputs[key]
        if isinstance(command, tuple) and command and command[0] in {"sbatch", "qsub"}:
            stdout = "Submitted batch job 12345\n" if command[0] == "sbatch" else "12345.cluster\n"
            return RemoteCommandResult(tuple(command), 0, stdout, "")
        if isinstance(command, tuple) and command and command[0] in {"squeue", "qstat"}:
            return RemoteCommandResult(tuple(command), 0, "RUNNING\n", "")
        return RemoteCommandResult(tuple(command) if isinstance(command, tuple) else (command,), 0, "", "")

    def mkdir(self, profile: RemoteProfile, remote_dir: str) -> RemoteCommandResult:
        self.files.setdefault(remote_dir.rstrip("/") + "/", "")
        return RemoteCommandResult(("mkdir", "-p", remote_dir), 0, "", "")

    def upload_text(self, profile: RemoteProfile, remote_path: str, text: str) -> RemoteCommandResult:
        self.files[remote_path] = text
        return RemoteCommandResult(("upload", remote_path), 0, "", "")

    def download_glob(self, profile: RemoteProfile, remote_dir: str, patterns: tuple[str, ...], local_dir: str | Path) -> list[Path]:
        out = Path(local_dir)
        out.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []
        prefix = remote_dir.rstrip("/") + "/"
        for remote_path, text in self.files.items():
            if not remote_path.startswith(prefix) or remote_path.endswith("/"):
                continue
            name = remote_path[len(prefix):].split("/", 1)[-1]
            path = out / name
            path.write_text(text, encoding="utf-8")
            written.append(path)
        return written
