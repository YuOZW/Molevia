from __future__ import annotations

"""Compact real-file regression fixture helpers for Molevia 1.1.94.

The goal of this module is deliberately modest: keep the default source-release
regression suite small, documented, and programmatically smoke-checkable while
leaving large/proprietary corpora as opt-in external fixtures.
"""

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from molecule_editor.core.documents import DocumentKind, document_kind_for_molecule
from molecule_editor.core.molecule_io import read_structure_file
from molecule_editor.workflow import WorkflowState, workflow_state_for_molecule


@dataclass(frozen=True)
class RegressionFixtureEntry:
    id: str
    path: str
    category: str
    format: str
    status: str
    purpose: str
    expected: Mapping[str, Any] = field(default_factory=dict)
    license: str = ""
    loadable: bool = True
    release_include: bool = True
    roadmap_class: str = ""

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "RegressionFixtureEntry":
        return cls(
            id=str(data.get("id", "")),
            path=str(data.get("path", "")),
            category=str(data.get("category", "")),
            format=str(data.get("format", "")),
            status=str(data.get("status", "")),
            purpose=str(data.get("purpose", "")),
            expected=dict(data.get("expected") or {}),
            license=str(data.get("license", "")),
            loadable=bool(data.get("loadable", True)),
            release_include=bool(data.get("release_include", True)),
            roadmap_class=str(data.get("roadmap_class") or data.get("format", "")),
        )


@dataclass(frozen=True)
class RegressionFixtureSmokeResult:
    fixture_id: str
    path: str
    format: str
    molecule_count: int
    atom_counts: tuple[int, ...]
    document_kinds: tuple[str, ...]
    read_only_values: tuple[bool, ...]
    workflow_states: tuple[str, ...]
    diagnostic_codes: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "fixture_id": self.fixture_id,
            "path": self.path,
            "format": self.format,
            "molecule_count": self.molecule_count,
            "atom_counts": list(self.atom_counts),
            "document_kinds": list(self.document_kinds),
            "read_only_values": list(self.read_only_values),
            "workflow_states": list(self.workflow_states),
            "diagnostic_codes": list(self.diagnostic_codes),
        }


def load_fixture_manifest(manifest_path: str | Path) -> dict[str, Any]:
    return json.loads(Path(manifest_path).read_text(encoding="utf-8"))


def available_regression_fixtures(manifest_path: str | Path) -> tuple[RegressionFixtureEntry, ...]:
    data = load_fixture_manifest(manifest_path)
    entries = [RegressionFixtureEntry.from_mapping(item) for item in data.get("existing_fixtures", [])]
    return tuple(entry for entry in entries if entry.status == "available")


def release_fixture_entries(manifest_path: str | Path) -> tuple[RegressionFixtureEntry, ...]:
    return tuple(entry for entry in available_regression_fixtures(manifest_path) if entry.release_include)


def loadable_regression_fixtures(manifest_path: str | Path) -> tuple[RegressionFixtureEntry, ...]:
    return tuple(entry for entry in available_regression_fixtures(manifest_path) if entry.loadable)


def fixture_roadmap_coverage(entries: Iterable[RegressionFixtureEntry]) -> dict[str, int]:
    coverage: dict[str, int] = {}
    for entry in entries:
        key = entry.roadmap_class or entry.format
        coverage[key] = coverage.get(key, 0) + 1
    return coverage


def _diagnostic_codes_from_metadata(metadata: Mapping[str, Any]) -> list[str]:
    codes: list[str] = []
    for item in metadata.get("cif_diagnostics") or []:
        if isinstance(item, Mapping) and item.get("code"):
            codes.append(str(item["code"]))
    report = metadata.get("cif_diagnostics_report") or {}
    if isinstance(report, Mapping):
        for item in report.get("diagnostics") or []:
            if isinstance(item, Mapping) and item.get("code"):
                codes.append(str(item["code"]))
    for item in metadata.get("calculation_reader_diagnostics") or []:
        if isinstance(item, Mapping) and item.get("code"):
            codes.append(str(item["code"]))
    for item in metadata.get("gaussian_messages") or []:
        if not isinstance(item, Mapping):
            continue
        text = str(item.get("text", ""))
        severity = str(item.get("severity", "")).lower()
        if "Error termination" in text:
            codes.append("gaussian.error_termination")
        elif "SCF has not converged" in text:
            codes.append("gaussian.scf_not_converged")
        elif severity == "warning":
            codes.append("gaussian.warning")
    return codes


def collect_fixture_diagnostic_codes(molecules: Sequence[Any]) -> tuple[str, ...]:
    codes: list[str] = []
    for mol in molecules:
        metadata = getattr(mol, "metadata", {}) or {}
        if isinstance(metadata, Mapping):
            codes.extend(_diagnostic_codes_from_metadata(metadata))
            crystal_summary = metadata.get("crystal_summary") or {}
            if isinstance(crystal_summary, Mapping):
                nested_meta = crystal_summary.get("metadata") or {}
                if isinstance(nested_meta, Mapping):
                    codes.extend(_diagnostic_codes_from_metadata(nested_meta))
            crystal = metadata.get("crystal_structure")
            crystal_meta = getattr(crystal, "metadata", None)
            if isinstance(crystal_meta, Mapping):
                codes.extend(_diagnostic_codes_from_metadata(crystal_meta))
    # Stable de-duplicated order.
    seen: set[str] = set()
    ordered: list[str] = []
    for code in codes:
        if code not in seen:
            ordered.append(code)
            seen.add(code)
    return tuple(ordered)


def _materialize_expected_lazy_diagnostics(
    molecules: Sequence[Any], entry: RegressionFixtureEntry
) -> None:
    expected = entry.expected or {}
    if not (expected.get("diagnostic_codes") or expected.get("diagnostic_code")):
        return
    crystals = []
    for mol in molecules:
        metadata = getattr(mol, "metadata", {}) or {}
        if not isinstance(metadata, Mapping):
            continue
        crystal = metadata.get("crystal_structure")
        if crystal is not None and crystal not in crystals:
            crystals.append(crystal)
    if not crystals:
        return
    from molecule_editor.crystal.lazy_analysis import ensure_cif_diagnostics

    for crystal in crystals:
        ensure_cif_diagnostics(crystal)


def smoke_load_regression_fixture(root: str | Path, entry: RegressionFixtureEntry) -> RegressionFixtureSmokeResult:
    if not entry.loadable:
        raise ValueError(f"Fixture {entry.id!r} is marked non-loadable")
    path = Path(root) / entry.path
    molecules = read_structure_file(str(path))
    _materialize_expected_lazy_diagnostics(molecules, entry)
    kinds: list[str] = []
    workflows: list[str] = []
    for mol in molecules:
        kind = document_kind_for_molecule(mol)
        kinds.append(kind.value if isinstance(kind, DocumentKind) else str(kind or ""))
        state = workflow_state_for_molecule(mol)
        workflows.append(state.value if isinstance(state, WorkflowState) else str(state))
    return RegressionFixtureSmokeResult(
        fixture_id=entry.id,
        path=entry.path,
        format=entry.format,
        molecule_count=len(molecules),
        atom_counts=tuple(len(getattr(mol, "atoms", []) or []) for mol in molecules),
        document_kinds=tuple(kinds),
        read_only_values=tuple(bool(getattr(mol, "read_only", False)) for mol in molecules),
        workflow_states=tuple(workflows),
        diagnostic_codes=collect_fixture_diagnostic_codes(molecules),
    )


def check_expected_smoke_result(entry: RegressionFixtureEntry, result: RegressionFixtureSmokeResult) -> list[str]:
    """Return human-readable expectation failures for a loaded fixture."""

    expected = entry.expected or {}
    failures: list[str] = []
    if "atom_count" in expected and result.atom_counts:
        if result.atom_counts[0] != int(expected["atom_count"]):
            failures.append(f"atom_count expected {expected['atom_count']} got {result.atom_counts[0]}")
    if "min_atom_count" in expected:
        minimum = int(expected["min_atom_count"])
        if not result.atom_counts or max(result.atom_counts) < minimum:
            failures.append(f"min_atom_count expected >= {minimum} got {result.atom_counts}")
    if "frame_count" in expected and result.molecule_count != int(expected["frame_count"]):
        failures.append(f"frame_count expected {expected['frame_count']} got {result.molecule_count}")
    if "document_kind" in expected and result.document_kinds:
        wanted = str(expected["document_kind"])
        if any(kind != wanted for kind in result.document_kinds):
            failures.append(f"document_kind expected all {wanted!r} got {result.document_kinds}")
    if "read_only" in expected and result.read_only_values:
        wanted_ro = bool(expected["read_only"])
        if any(value != wanted_ro for value in result.read_only_values):
            failures.append(f"read_only expected all {wanted_ro!r} got {result.read_only_values}")
    if "workflow" in expected and result.workflow_states:
        wanted_workflow = str(expected["workflow"])
        if any(state != wanted_workflow for state in result.workflow_states):
            failures.append(f"workflow expected all {wanted_workflow!r} got {result.workflow_states}")
    expected_codes = expected.get("diagnostic_codes") or []
    if expected_codes:
        missing = [str(code) for code in expected_codes if str(code) not in result.diagnostic_codes]
        if missing:
            failures.append(f"diagnostic_codes missing {missing!r} got {result.diagnostic_codes}")
    single_code = expected.get("diagnostic_code")
    if single_code and str(single_code) not in result.diagnostic_codes:
        failures.append(f"diagnostic_code missing {single_code!r} got {result.diagnostic_codes}")
    return failures


def release_fixture_size_violations(root: str | Path, manifest_path: str | Path) -> tuple[str, ...]:
    data = load_fixture_manifest(manifest_path)
    limit = int((data.get("policy") or {}).get("release_size_limit_bytes_per_fixture", 200_000))
    root_path = Path(root)
    violations: list[str] = []
    for entry in release_fixture_entries(manifest_path):
        p = root_path / entry.path
        if p.exists() and p.stat().st_size > limit:
            violations.append(f"{entry.path}: {p.stat().st_size} > {limit}")
    return tuple(violations)
