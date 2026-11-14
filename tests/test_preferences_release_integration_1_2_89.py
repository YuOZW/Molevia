from __future__ import annotations

from molecule_editor.config.preferences_store import load_startup_preferences, save_canonical_preferences
from molecule_editor.config.ui_state import UIState, load_ui_state, save_ui_state
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.preferences import (
    BuilderPreferences,
    CrystalDisplayPreferences,
    MoleviaPreferences,
    ProgramPathPreferences,
    RemoteDefaultPreferences,
    VisualPreferences,
)
from molecule_editor.settings.resolver import SettingsResolver
from molecule_editor.settings.runtime_profile import GlobalRuntimeSettings
from molecule_editor.settings.scopes import SettingScope, SettingsWriteTarget
from molecule_editor.settings.structure_profile import StructureSettingsProfile
from molecule_editor.settings.writer import SettingsWriter


def test_preferences_restart_roundtrip_keeps_connected_defaults_and_ui_state_separate(tmp_path) -> None:
    preferences_path = tmp_path / "preferences.json"
    ui_state_path = tmp_path / "ui_state.json"
    preferences = MoleviaPreferences(
        visual=VisualPreferences(
            color_mode="Monochrome",
            rotation_sensitivity=5.5,
            wheel_zoom_factor=1.25,
            visual_preset="publication",
        ),
        builder=BuilderPreferences(template_path=str(tmp_path / "functional_groups.json")),
        crystal_display=CrystalDisplayPreferences(
            color_by_molecule=True,
            adp_probability=90,
            default_packing_mode="unit_cell",
        ),
        program_paths=ProgramPathPreferences(psi4_command="psi4-custom", lammps_command="lmp-custom"),
        remote_defaults=RemoteDefaultPreferences(
            scheduler="pbs",
            queue="workq",
            walltime="02:30:00",
            ncores=12,
            memory="24GB",
        ),
    )
    ui_state = UIState(
        last_file_dialog_directory=str(tmp_path),
        last_workspace_mode="crystal",
        window_geometry="geometry64",
        active_tab_index=2,
    )

    save_ui_state(ui_state, ui_state_path)
    save_canonical_preferences(preferences, path=preferences_path)
    reloaded = load_startup_preferences(path=preferences_path)

    assert reloaded.visual.rotation_sensitivity == 5.5
    assert reloaded.visual.wheel_zoom_factor == 1.25
    assert reloaded.builder.template_path == str(tmp_path / "functional_groups.json")
    assert reloaded.crystal_display.color_by_molecule is True
    assert reloaded.crystal_display.adp_probability == 90
    assert reloaded.program_paths.psi4_command == "psi4-custom"
    assert reloaded.program_paths.lammps_command == "lmp-custom"
    assert reloaded.remote_defaults == preferences.remote_defaults
    assert load_ui_state(ui_state_path) == ui_state
    assert "window_geometry" not in reloaded.to_dict()
    assert "last_workspace_mode" not in reloaded.to_dict()


def test_persistent_preferences_update_does_not_replace_structure_override_after_restart(tmp_path) -> None:
    preferences_path = tmp_path / "preferences.json"
    initial = MoleviaPreferences(visual=VisualPreferences(color_mode="Default"))
    save_canonical_preferences(initial, path=preferences_path)
    preferences = load_startup_preferences(path=preferences_path)
    runtime = GlobalRuntimeSettings.from_preferences(preferences)
    writer = SettingsWriter(preferences, runtime)
    molecule = Molecule(name="structure", path="", atoms=[Atom("C", 0.0, 0.0, 0.0)])
    profile = StructureSettingsProfile(molecule)
    profile.set_section_scope("visual", SettingScope.STRUCTURE)
    profile.set("visual.color_mode", "Monochrome")

    writer.write("visual.color_mode", "Default", target=SettingsWriteTarget.PERSISTENT)
    resolver = SettingsResolver(writer.preferences, runtime)

    assert resolver.resolve("visual.color_mode", molecule) == "Monochrome"
    assert profile.get("visual.color_mode") == "Monochrome"
