from __future__ import annotations

import re
from pathlib import Path

import pytest

from molecule_editor.config.app_settings import AppSettings
from molecule_editor.core.models import Molecule
from molecule_editor.settings import (
    DEFAULT_SETTINGS_REGISTRY,
    GlobalRuntimeSettings,
    PersistentSettingsProfile,
    SettingScope,
    SettingsResolver,
    SettingsWriter,
    StructureSettingsProfile,
)
from molecule_editor.settings.structure_profile import STRUCTURE_SETTINGS_METADATA_KEY

ROOT = Path(__file__).resolve().parents[1]
DOCS_SETTINGS = ROOT / "docs" / "reference" / "settings"
REGISTRY_DOC = DOCS_SETTINGS / "settings_registry.md"
REQUIRED_DOCS = (
    DOCS_SETTINGS / "scoped_settings_design.md",
    DOCS_SETTINGS / "user_settings_ui.md",
    REGISTRY_DOC,
)


def _sample_value_for_key(key: str) -> object:
    definition = DEFAULT_SETTINGS_REGISTRY.get(key)
    if definition.allowed_values:
        for candidate in definition.allowed_values:
            if candidate != definition.default_value:
                return candidate
        return definition.allowed_values[0]
    if key == "crystal.packing_range":
        return ((-1, 1), (0, 2), (0, 0))
    if key == "crystal.min_occupancy_filter":
        return 0.5
    if definition.value_type is bool:
        return not bool(definition.default_value)
    if definition.value_type is int:
        return int(definition.default_value or 0) + 1
    if definition.value_type is float:
        return float(definition.default_value or 0.0) + 0.25
    if definition.value_type is str:
        return f"{definition.default_value or 'value'}"
    return definition.default_value


def _crystal_molecule() -> Molecule:
    return Molecule("registry-test", "", [], metadata={"crystal_structure": object()})


def test_every_registered_setting_declares_required_metadata_and_scope_behavior() -> None:
    registry = DEFAULT_SETTINGS_REGISTRY
    section_keys = set(registry.sections)

    assert registry.settings
    assert section_keys == {"visual", "crystal", "crystal_overlay", "analysis", "camera"}

    for key, definition in registry.settings.items():
        assert definition.section in section_keys, key
        assert key in registry.keys_for_section(definition.section), key
        assert definition.label.strip(), key
        assert definition.default_value is not None or type(None) in (
            definition.value_type if isinstance(definition.value_type, tuple) else (definition.value_type,)
        ), key
        assert definition.value_type is not None, key
        assert definition.invalidates, key
        normalized = definition.normalize(definition.default_value, _crystal_molecule())
        assert normalized == definition.normalize(definition.to_storage(normalized), _crystal_molecule()), key

    for section_key, section in registry.sections.items():
        assert section.setting_keys, section_key
        assert len(section.setting_keys) == len(set(section.setting_keys)), section_key
        for key in section.setting_keys:
            assert registry.get(key).section == section_key


def test_resolver_and_profiles_roundtrip_all_registered_settings() -> None:
    registry = DEFAULT_SETTINGS_REGISTRY
    app_settings = AppSettings()
    runtime = GlobalRuntimeSettings.from_app_settings(app_settings, registry)
    persistent = PersistentSettingsProfile(app_settings, registry)
    writer = SettingsWriter(app_settings, runtime, registry)
    resolver = SettingsResolver(app_settings, runtime, registry)
    mol = _crystal_molecule()
    profile = StructureSettingsProfile(mol, registry)

    for key in registry.settings:
        sample = _sample_value_for_key(key)
        runtime_value = runtime.set(key, sample, registry)
        assert resolver.resolve(key, None) == registry.get(key).normalize(runtime_value)

        structure_value = writer.write(key, sample, target="structure", molecule=mol)
        assert profile.get_section_scope(registry.get(key).section) is SettingScope.STRUCTURE
        assert resolver.resolve(key, mol) == registry.get(key).normalize(structure_value, mol)
        assert key in mol.metadata[STRUCTURE_SETTINGS_METADATA_KEY]

        if persistent.has_persistent_storage(key):
            persisted = persistent.set(key, sample)
            assert persistent.get(key) == registry.get(key).normalize(persisted)
        else:
            with pytest.raises(KeyError):
                persistent.set(key, sample)
            assert persistent.get(key) == registry.get(key).default_value


def test_settings_documentation_files_exist_and_registry_table_is_complete() -> None:
    registry = DEFAULT_SETTINGS_REGISTRY
    for path in REQUIRED_DOCS:
        assert path.is_file(), path
        text = path.read_text(encoding="utf-8")
        assert text.strip()

    registry_doc = REGISTRY_DOC.read_text(encoding="utf-8")
    documented_keys = set(re.findall(r"^\| `(.*?)` ", registry_doc, flags=re.MULTILINE))
    assert documented_keys == set(registry.settings)

    documented_sections = set(re.findall(r"^## Section: `(.*?)`", registry_doc, flags=re.MULTILINE))
    assert documented_sections == set(registry.sections)

    for key, definition in registry.settings.items():
        row_pattern = re.compile(rf"^\| `{re.escape(key)}` \| `{re.escape(definition.section)}` \|", re.MULTILINE)
        assert row_pattern.search(registry_doc), key
        assert definition.label in registry_doc, key


def test_settings_docs_do_not_reference_unknown_backtick_settings_keys() -> None:
    registry_keys = set(DEFAULT_SETTINGS_REGISTRY.settings)
    allowed_patterns = {"crystal.*", "crystal_overlay.*", "analysis.*", "visual.*", "camera.*"}
    setting_like = re.compile(r"`((?:visual|crystal|crystal_overlay|analysis|camera)\.[A-Za-z0-9_.*-]+)`")

    unknown: dict[str, list[str]] = {}
    for path in DOCS_SETTINGS.glob("*.md"):
        text = path.read_text(encoding="utf-8")
        for match in setting_like.finditer(text):
            key = match.group(1)
            if key not in registry_keys and key not in allowed_patterns:
                unknown.setdefault(path.name, []).append(key)

    assert unknown == {}
