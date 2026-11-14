from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.preferences import MoleviaPreferences, VisualPreferences
from molecule_editor.settings.resolver import SettingsResolver
from molecule_editor.settings.runtime_profile import GlobalRuntimeSettings
from molecule_editor.settings.scopes import SettingScope, SettingsWriteTarget
from molecule_editor.settings.structure_profile import StructureSettingsProfile
from molecule_editor.settings.writer import SettingsWriter


def test_persistent_edit_does_not_delete_or_override_structure_specific_value():
    prefs = MoleviaPreferences(visual=VisualPreferences(color_mode="Default"))
    runtime = GlobalRuntimeSettings.from_preferences(prefs)
    resolver = SettingsResolver(prefs, runtime)
    writer = SettingsWriter(prefs, runtime)
    mol = Molecule(name="x", path="", atoms=[Atom("C", 0.0, 0.0, 0.0)])

    profile = StructureSettingsProfile(mol)
    profile.set_section_scope("visual", SettingScope.STRUCTURE)
    profile.set("visual.color_mode", "Monochrome")

    writer.write("visual.color_mode", "Default", target=SettingsWriteTarget.PERSISTENT)
    assert resolver.resolve("visual.color_mode", mol) == "Monochrome"
    assert profile.get("visual.color_mode") == "Monochrome"
