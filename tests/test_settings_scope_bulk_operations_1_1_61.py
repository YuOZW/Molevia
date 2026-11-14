from __future__ import annotations

import numpy as np
import pytest

from tests.qt_test_utils import make_qt_app

from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.packing import build_display_molecule
from molecule_editor.settings import DisplayGeometryCacheKey, SettingScope, StructureSettingsProfile
from molecule_editor.settings.dirty import clear_molecule_dirty


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _identity() -> SymmetryOperation:
    return SymmetryOperation(0, np.eye(3), np.zeros(3), "x,y,z")


def _crystal_molecule(name: str):
    crystal = CrystalStructure(
        name=name,
        path="",
        cell=UnitCell.from_parameters(10.0, 10.0, 10.0, 90.0, 90.0, 90.0),
        sites_asym=[CrystalSite("C1", "C", np.asarray([0.10, 0.20, 0.30], dtype=float))],
        symmetry_ops=[_identity()],
    )
    mol = build_display_molecule(crystal, "asymmetric")
    mol.name = name
    return mol


def _profile(mol, win):  # noqa: ANN001
    return StructureSettingsProfile(mol, win.settings_registry)


def test_tree_context_menu_collects_multiple_selected_structures(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        first = _crystal_molecule("bulk-a")
        second = _crystal_molecule("bulk-b")
        win._add_molecule(first, activate=True)
        win._add_molecule(second, activate=True)
        assert win.tree.selectionMode().name == "ExtendedSelection"

        item1 = win._mol_tree_items[id(first)]
        item2 = win._mol_tree_items[id(second)]
        item1.setSelected(True)
        item2.setSelected(True)

        selected = win._settings_scope_tree_molecules(item1)

        assert selected == [first, second]
    finally:
        win.close()


def test_bulk_follow_runtime_switches_multiple_structures_without_deleting_overrides(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        first = _crystal_molecule("runtime-a")
        second = _crystal_molecule("runtime-b")
        win._add_molecule(first, activate=True)
        win._add_molecule(second, activate=True)
        for mol in (first, second):
            win.settings_writer.enable_structure_override_from_runtime(mol, "visual", preserve_existing=False)
            win.settings_writer.write("visual.color_mode", "Monochrome", target="structure", molecule=mol)
            assert _profile(mol, win).get_section_scope("visual") is SettingScope.STRUCTURE

        changed = win.bulk_set_molecules_follow_runtime([first, second])

        assert changed == 2
        for mol in (first, second):
            profile = _profile(mol, win)
            assert profile.get_section_scope("visual") is SettingScope.RUNTIME
            # 1.1.61 policy: bulk follow-runtime keeps the stored override so
            # switching back to structure settings can restore it.
            assert mol.metadata["structure_settings"]["visual.color_mode"] == "Monochrome"
            assert win.settings_resolver.resolve("visual.color_mode", mol) == win.runtime_settings.get("visual.color_mode")
    finally:
        win.close()


def test_bulk_reset_to_persistent_defaults_sets_structure_values(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _crystal_molecule("persistent-reset")
        win._add_molecule(mol, activate=True)
        win.runtime_settings.set("visual.color_mode", "Monochrome", win.settings_registry)
        win.runtime_settings.set("analysis.void_grid", 48, win.settings_registry)

        changed = win.bulk_reset_molecules_to_persistent_defaults([mol])

        assert changed == 1
        profile = _profile(mol, win)
        assert profile.get_section_scope("visual") is SettingScope.STRUCTURE
        assert profile.get_section_scope("analysis") is SettingScope.STRUCTURE
        assert mol.metadata["structure_settings"]["visual.color_mode"] == win.app_settings.default_color_mode
        assert mol.metadata["structure_settings"]["analysis.void_grid"] == win.settings_registry.get("analysis.void_grid").default_value
        assert win.settings_resolver.resolve("visual.color_mode", mol) == win.app_settings.default_color_mode
        assert win.runtime_settings.get("visual.color_mode") == "Monochrome"
    finally:
        win.close()


def test_bulk_copy_runtime_redraws_only_active_and_marks_hidden_dirty(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        hidden = _crystal_molecule("hidden-runtime-copy")
        active = _crystal_molecule("active-runtime-copy")
        win._add_molecule(hidden, activate=True)
        win._add_molecule(active, activate=True)
        clear_molecule_dirty(hidden)
        clear_molecule_dirty(active)
        assert win.view.molecule is active
        assert hidden.metadata.get("crystal_display_mode") == "asymmetric"
        assert active.metadata.get("crystal_display_mode") == "asymmetric"

        win.runtime_settings.set("crystal.display_mode", "packing_2x2x2", win.settings_registry)
        win.runtime_settings.set("crystal.raw_asu_symmetry_expansion", False, win.settings_registry)
        win.runtime_settings.set("crystal.molecule_preserving_packing", True, win.settings_registry)
        win.runtime_settings.set("crystal.packing_range", ((0, 2), (0, 2), (0, 2)), win.settings_registry)

        changed = win.bulk_copy_runtime_settings_to_molecules([hidden, active])

        assert changed == 2
        assert hidden.metadata.get("crystal_display_mode") == "asymmetric"
        assert active.metadata.get("crystal_display_mode") == "packing_2x2x2"
        assert "crystal_geometry" in set(hidden.metadata.get("settings_dirty_categories", []))
        assert "crystal_geometry" not in set(active.metadata.get("settings_dirty_categories", []))
        assert hidden.metadata["structure_settings"]["crystal.display_mode"] == "packing_2x2x2"
        assert active.metadata["structure_settings"]["crystal.display_mode"] == "packing_2x2x2"
    finally:
        win.close()


def test_bulk_publish_structure_settings_to_runtime_updates_followers(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        source = _crystal_molecule("publish-source")
        follower = _crystal_molecule("publish-follower")
        win._add_molecule(source, activate=True)
        win._add_molecule(follower, activate=True)
        win.settings_writer.enable_structure_override_from_runtime(source, "visual", preserve_existing=False)
        win.settings_writer.write("visual.color_mode", "Monochrome", target="structure", molecule=source)
        assert _profile(follower, win).get_section_scope("visual") is SettingScope.RUNTIME

        updated = win.bulk_publish_molecule_settings_to_runtime(source)

        assert updated > 0
        assert win.runtime_settings.get("visual.color_mode") == "Monochrome"
        assert win.settings_resolver.resolve("visual.color_mode", follower) == "Monochrome"
        # Publishing does not erase the source structure override.
        assert _profile(source, win).get_section_scope("visual") is SettingScope.STRUCTURE
        assert source.metadata["structure_settings"]["visual.color_mode"] == "Monochrome"
    finally:
        win.close()


def test_bulk_runtime_copy_does_not_eagerly_rebuild_hidden_display_geometry_cache(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        hidden = _crystal_molecule("cache-hidden")
        active = _crystal_molecule("cache-active")
        win._add_molecule(hidden, activate=True)
        win._add_molecule(active, activate=True)
        crystal_values = win.settings_resolver.resolve_section("crystal", hidden)
        key = DisplayGeometryCacheKey.from_crystal_settings(hidden, crystal_values)
        win.display_geometry_cache.put(key, hidden)
        before_keys = tuple(win.display_geometry_cache.keys())
        clear_molecule_dirty(hidden)

        win.runtime_settings.set("crystal.display_mode", "packing_2x2x2", win.settings_registry)
        win.runtime_settings.set("crystal.packing_range", ((0, 2), (0, 2), (0, 2)), win.settings_registry)
        win.bulk_copy_runtime_settings_to_molecules([hidden])

        assert tuple(win.display_geometry_cache.keys()) == before_keys
        assert hidden.metadata.get("crystal_display_mode") == "asymmetric"
        assert "crystal_geometry" in set(hidden.metadata.get("settings_dirty_categories", []))
    finally:
        win.close()
