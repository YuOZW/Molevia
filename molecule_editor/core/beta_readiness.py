from __future__ import annotations

"""Beta-readiness helpers for Molevia 1.1.103.

The checks in this module are deliberately GUI-neutral.  They make the final
alpha-to-beta handoff auditable without importing PySide6/VTK: documentation,
shortcut consistency, settings migration compatibility, sample-project presence,
and release checklist coverage can all be verified in lightweight CI.
"""

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Iterable

from molecule_editor.config.app_settings import AppSettings
from molecule_editor.core.docs_manifest import required_beta_paths, runtime_help_paths
from molecule_editor.core.models import Molecule
from molecule_editor.core.shortcut_registry import find_shortcut_conflicts
from molecule_editor.settings.registry import DEFAULT_SETTINGS_REGISTRY
from molecule_editor.settings.resolver import SettingsResolver
from molecule_editor.settings.runtime_profile import GlobalRuntimeSettings


@dataclass(frozen=True)
class BetaDocRequirement:
    relative_path: str
    title: str
    packaged_relative_path: str | None = None


@dataclass(frozen=True)
class BetaDocStatus:
    relative_path: str
    title: str
    exists: bool
    packaged_exists: bool


@dataclass(frozen=True)
class ReleaseChecklistItem:
    item_id: str
    title: str
    required: bool = True
    done: bool = True
    note: str = ""


@dataclass(frozen=True)
class SettingsMigrationFinalCheck:
    ok: bool
    effective_values: dict[str, Any]
    errors: tuple[str, ...] = ()


@dataclass(frozen=True)
class BetaReadinessReport:
    ready: bool
    docs: tuple[BetaDocStatus, ...]
    shortcut_conflicts: dict[str, list[str]]
    checklist: tuple[ReleaseChecklistItem, ...]
    sample_project_ok: bool
    settings_migration_ok: bool

    @property
    def checklist_complete(self) -> bool:
        return all((not item.required) or item.done for item in self.checklist)

    def to_text(self) -> str:
        lines = ["Molevia beta readiness report", ""]
        lines.append(f"ready: {self.ready}")
        lines.append(f"sample project: {'ok' if self.sample_project_ok else 'missing/incomplete'}")
        lines.append(f"settings migration: {'ok' if self.settings_migration_ok else 'needs attention'}")
        lines.append("")
        lines.append("Documentation")
        for doc in self.docs:
            status = "ok" if doc.exists and doc.packaged_exists else "missing"
            lines.append(f"- {status}: {doc.relative_path}")
        lines.append("")
        lines.append("Shortcut conflicts")
        if self.shortcut_conflicts:
            for sequence, actions in sorted(self.shortcut_conflicts.items()):
                lines.append(f"- {sequence}: {', '.join(actions)}")
        else:
            lines.append("- none")
        lines.append("")
        lines.append("Release checklist")
        for item in self.checklist:
            mark = "x" if item.done else " "
            lines.append(f"- [{mark}] {item.item_id}: {item.title}")
        return "\n".join(lines).rstrip() + "\n"


def required_beta_docs() -> tuple[BetaDocRequirement, ...]:
    runtime = set(runtime_help_paths())
    titles = {
        "user/quick_start.md": "Quick start",
        "user/workflow_help.md": "Workflow help",
        "user/user_manual.md": "User manual",
        "user/keyboard_shortcuts.md": "Keyboard shortcuts",
        "user/known_limitations.md": "Beta known limitations",
        "user/troubleshooting.md": "Troubleshooting",
        "developer/release/release_checklist.md": "Beta release checklist",
    }
    requirements: list[BetaDocRequirement] = []
    for relative in required_beta_paths():
        packaged = f"molecule_editor/docs/{relative}" if relative in runtime else None
        requirements.append(
            BetaDocRequirement(
                f"docs/{relative}",
                titles.get(relative, Path(relative).stem.replace("_", " ").title()),
                packaged,
            )
        )
    return tuple(requirements)



def release_checklist_items() -> tuple[ReleaseChecklistItem, ...]:
    return (
        ReleaseChecklistItem("tests", "Run compileall, smoke checks, static checks, GUI refactor checks, and pytest."),
        ReleaseChecklistItem("docs", "Ship quick start, workflow help, user manual, shortcuts, troubleshooting, and beta docs."),
        ReleaseChecklistItem("release_zip", "Build source ZIP without caches, dist outputs, or test_calculation_logs."),
        ReleaseChecklistItem("settings_migration", "Verify old metadata resolves through SettingsResolver without forcing new overrides."),
        ReleaseChecklistItem("known_limitations", "Publish beta known limitations instead of hiding incomplete commercial-software parity gaps."),
        ReleaseChecklistItem("sample_projects", "Include lightweight sample_project workflows for tutorials and smoke checks."),
        ReleaseChecklistItem("shortcuts", "Validate default shortcut registry has no conflicts."),
        ReleaseChecklistItem("autosave", "Crash-safe autosave is documented as a beta follow-up unless explicitly enabled."),
    )


def beta_doc_statuses(root: Path) -> tuple[BetaDocStatus, ...]:
    root = Path(root)
    statuses: list[BetaDocStatus] = []
    for requirement in required_beta_docs():
        packaged = requirement.packaged_relative_path
        statuses.append(
            BetaDocStatus(
                relative_path=requirement.relative_path,
                title=requirement.title,
                exists=(root / requirement.relative_path).is_file(),
                packaged_exists=True if packaged is None else (root / packaged).is_file(),
            )
        )
    return tuple(statuses)


def sample_project_manifest(root: Path) -> dict[str, Any]:
    path = Path(root) / "sample_project" / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("sample_project/manifest.json must contain a JSON object")
    return data


def sample_project_is_ready(root: Path) -> bool:
    try:
        manifest = sample_project_manifest(root)
    except Exception:
        return False
    files = manifest.get("files") or []
    workflows = set(manifest.get("workflows") or [])
    required_workflows = {"remote_gaussian", "xtb", "psi4", "lammps", "crystal"}
    if not required_workflows.issubset(workflows):
        return False
    return all((Path(root) / "sample_project" / str(relative)).is_file() for relative in files)


def settings_migration_final_check(molecule: Molecule | None = None) -> SettingsMigrationFinalCheck:
    if molecule is None:
        molecule = Molecule("legacy", "", atoms=[], bonds=[], metadata={"crystal_display_mode": "unit_cell"})
    settings = AppSettings()
    runtime = GlobalRuntimeSettings.from_app_settings(settings, DEFAULT_SETTINGS_REGISTRY)
    resolver = SettingsResolver(settings, runtime, DEFAULT_SETTINGS_REGISTRY)
    keys = (
        "visual.display_mode",
        "crystal.display_mode",
        "crystal_overlay.ellipsoid_style",
        "analysis.void_probe_radius",
    )
    values: dict[str, Any] = {}
    errors: list[str] = []
    for key in keys:
        try:
            values[key] = resolver.resolve(key, molecule)
        except Exception as exc:  # pragma: no cover - defensive diagnostics path
            errors.append(f"{key}: {exc}")
    return SettingsMigrationFinalCheck(ok=not errors, effective_values=values, errors=tuple(errors))


def beta_readiness_report(root: Path) -> BetaReadinessReport:
    root = Path(root)
    docs = beta_doc_statuses(root)
    conflicts = find_shortcut_conflicts()
    migration = settings_migration_final_check()
    sample_ok = sample_project_is_ready(root)
    checklist = release_checklist_items()
    ready = all(doc.exists and doc.packaged_exists for doc in docs) and not conflicts and migration.ok and sample_ok and all(
        (not item.required) or item.done for item in checklist
    )
    return BetaReadinessReport(
        ready=ready,
        docs=docs,
        shortcut_conflicts=conflicts,
        checklist=checklist,
        sample_project_ok=sample_ok,
        settings_migration_ok=migration.ok,
    )


def beta_readiness_text(root: Path) -> str:
    return beta_readiness_report(root).to_text()


def missing_beta_docs(root: Path) -> tuple[str, ...]:
    return tuple(status.relative_path for status in beta_doc_statuses(root) if not status.exists or not status.packaged_exists)


__all__ = [
    "BetaDocRequirement",
    "BetaDocStatus",
    "BetaReadinessReport",
    "ReleaseChecklistItem",
    "SettingsMigrationFinalCheck",
    "beta_doc_statuses",
    "beta_readiness_report",
    "beta_readiness_text",
    "missing_beta_docs",
    "release_checklist_items",
    "required_beta_docs",
    "sample_project_is_ready",
    "sample_project_manifest",
    "settings_migration_final_check",
]
