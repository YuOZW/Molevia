from __future__ import annotations

"""GUI-neutral model for editing remote profiles."""

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Iterable

from molecule_editor.core.remote_profiles import RemoteProfile, default_remote_profile, load_remote_profiles, save_remote_profiles


@dataclass(frozen=True)
class RemoteProfileValidation:
    profile_name: str
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.errors

    def message(self) -> str:
        lines = []
        lines.extend("エラー: " + item for item in self.errors)
        lines.extend("警告: " + item for item in self.warnings)
        return "\n".join(lines)


class RemoteProfileManagerModel:
    def __init__(self, profiles: Iterable[RemoteProfile] | None = None) -> None:
        self.profiles: list[RemoteProfile] = list(profiles or [default_remote_profile()])
        if not self.profiles:
            self.profiles = [default_remote_profile()]

    @classmethod
    def from_file(cls, path: str | Path) -> "RemoteProfileManagerModel":
        return cls(load_remote_profiles(path))

    def save(self, path: str | Path) -> Path:
        return save_remote_profiles(self.profiles, path)

    def names(self) -> list[str]:
        return [profile.name for profile in self.profiles]

    def get(self, name: str) -> RemoteProfile | None:
        for profile in self.profiles:
            if profile.name == name:
                return profile
        return None

    def validate(self, profile: RemoteProfile) -> RemoteProfileValidation:
        errors: list[str] = []
        warnings: list[str] = []
        if not profile.name.strip():
            errors.append("プロファイル名が空です。")
        duplicates = [p for p in self.profiles if p.name == profile.name]
        if len(duplicates) > 1:
            errors.append(f"同名のプロファイルが重複しています: {profile.name}")
        if not profile.host.strip():
            errors.append("リモートホストが空です。")
        host = profile.host.strip().lower()
        if host.endswith("example.jp") or host.endswith("example.com"):
            errors.append("example.jp / example.com のサンプルホストは投入先として使用できません。")
        if not profile.remote_workdir.strip():
            errors.append("リモート作業ディレクトリが空です。")
        if profile.port < 1 or profile.port > 65535:
            errors.append("SSHポートは1～65535の範囲で指定してください。")
        if profile.cores < 1:
            errors.append("コア数は1以上にしてください。")
        if profile.memory_gb < 1:
            errors.append("メモリは1 GB以上にしてください。")
        if "password" in "\n".join(profile.environment_lines).lower():
            warnings.append("環境設定コマンドに 'password' が含まれています。秘密情報はプロファイルへ保存しないでください。")
        for program in ("gaussian", "xtb", "psi4", "lammps"):
            if not profile.command_for(program):
                warnings.append(f"{program} の実行コマンドテンプレートが空です。")
        return RemoteProfileValidation(profile.name, tuple(errors), tuple(warnings))

    def validate_all(self) -> list[RemoteProfileValidation]:
        return [self.validate(profile) for profile in self.profiles]

    def upsert(self, profile: RemoteProfile) -> RemoteProfile:
        self.profiles = [item for item in self.profiles if item.name != profile.name]
        self.profiles.append(profile)
        self.profiles.sort(key=lambda p: p.name.lower())
        return profile

    def remove(self, name: str) -> bool:
        before = len(self.profiles)
        self.profiles = [profile for profile in self.profiles if profile.name != name]
        if not self.profiles:
            self.profiles = [default_remote_profile()]
        return len(self.profiles) != before

    def duplicate(self, name: str) -> RemoteProfile | None:
        source = self.get(name)
        if source is None:
            return None
        base = source.name + "_copy"
        candidate = base
        i = 2
        while self.get(candidate) is not None:
            candidate = f"{base}{i}"
            i += 1
        clone = replace(source, name=candidate)
        return self.upsert(clone)


__all__ = ["RemoteProfileManagerModel", "RemoteProfileValidation"]
