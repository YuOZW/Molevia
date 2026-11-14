from __future__ import annotations

from molecule_editor.config.app_settings import AppSettings
from molecule_editor.core.models import Molecule
from molecule_editor.settings import GlobalRuntimeSettings, SettingsResolver
from molecule_editor.settings.migration import migrate_legacy_structure_settings


def test_resolver_does_not_create_structure_settings_for_runtime_scope() -> None:
    mol = Molecule(
        "mol",
        "",
        [],
        metadata={
            "camera_projection_mode": "Perspective",
            "crystal_display_mode": "packing_2x2x2",
            "crystal_cell_ranges": ((0, 2), (0, 2), (0, 2)),
        },
    )
    resolver = SettingsResolver(AppSettings(), GlobalRuntimeSettings())

    assert resolver.section_scope(mol, "visual").value == "runtime"
    assert resolver.section_scope(mol, "crystal").value == "runtime"
    assert "structure_settings" not in mol.metadata


def test_explicit_legacy_migration_still_populates_structure_settings() -> None:
    mol = Molecule(
        "mol",
        "",
        [],
        metadata={
            "camera_projection_mode": "Perspective",
            "crystal_display_mode": "packing_2x2x2",
            "crystal_cell_ranges": ((0, 2), (0, 2), (0, 2)),
            "crystal_raw_symmetry_expansion": True,
        },
    )

    assert migrate_legacy_structure_settings(mol) is True
    assert mol.metadata["structure_settings"]["camera.projection_mode"] == "Perspective"
    assert mol.metadata["structure_settings"]["crystal.display_mode"] == "packing_2x2x2"
    assert mol.metadata["structure_settings"]["crystal.raw_asu_symmetry_expansion"] is True
