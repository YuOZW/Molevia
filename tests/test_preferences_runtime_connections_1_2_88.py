from __future__ import annotations

from pathlib import Path

from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.preferences import (
    CrystalDisplayPreferences,
    FileLoadingPreferences,
    ProgramPathPreferences,
    RemoteDefaultPreferences,
)
from molecule_editor.core.preferences_runtime import (
    document_load_options_from_preferences,
    remote_memory_gb,
)


def test_crystal_color_preference_enters_document_load_options() -> None:
    options = document_load_options_from_preferences(
        FileLoadingPreferences(),
        crystal_display_preferences=CrystalDisplayPreferences(color_by_molecule=True),
    )
    assert isinstance(options, DocumentLoadOptions)
    assert options.cif_color_by_molecule is True


def test_remote_memory_parser_accepts_preferences_format() -> None:
    assert remote_memory_gb("8GB") == 8
    assert remote_memory_gb("16 GB") == 16
    assert remote_memory_gb("2048MB") == 2
    assert remote_memory_gb("bad", default=12) == 12


def test_program_preferences_keep_explicit_local_commands() -> None:
    prefs = ProgramPathPreferences(psi4_command="C:/tools/psi4.exe", lammps_command="C:/tools/lmp.exe")
    assert prefs.psi4_command.endswith("psi4.exe")
    assert prefs.lammps_command.endswith("lmp.exe")
