from __future__ import annotations

import numpy as np

from molecule_editor.core.models import Molecule
from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.packing import build_display_molecule, apply_crystal_view_to_molecule
from molecule_editor.settings import SettingScope, SettingsWriteTarget, StructureSettingsProfile
from molecule_editor.settings.registry import DEFAULT_SETTINGS_REGISTRY
from molecule_editor.settings.runtime_profile import GlobalRuntimeSettings
from molecule_editor.settings.resolver import SettingsResolver
from molecule_editor.settings.writer import SettingsWriter
from molecule_editor.config.app_settings import AppSettings


def _identity() -> SymmetryOperation:
    return SymmetryOperation(0, np.eye(3), np.zeros(3), "x,y,z")


def _crystal() -> CrystalStructure:
    cell = UnitCell.from_parameters(8.0, 8.0, 8.0, 90.0, 90.0, 90.0)
    return CrystalStructure(
        name="disorder-adp",
        path="sample.cif",
        cell=cell,
        sites_asym=[
            CrystalSite("C1A", "C", np.asarray([0.10, 0.20, 0.30]), occupancy=0.60, disorder_assembly="A", disorder_group="1", uij=np.diag([0.02, 0.03, 0.04])),
            CrystalSite("C1B", "C", np.asarray([0.20, 0.20, 0.30]), occupancy=0.40, disorder_assembly="A", disorder_group="2", uij=np.diag([0.01, 0.02, 0.03])),
            CrystalSite("O1", "O", np.asarray([0.50, 0.50, 0.50]), occupancy=1.00, uiso=0.025),
        ],
        symmetry_ops=[_identity()],
        metadata={"raw_scalars": {"_audit_creation_method": "test"}},
    )


def test_1_1_91_settings_registry_contains_disorder_and_adp_ui_keys() -> None:
    registry = DEFAULT_SETTINGS_REGISTRY
    crystal_keys = set(registry.keys_for_section("crystal"))
    overlay_keys = set(registry.keys_for_section("crystal_overlay"))

    assert "crystal.disorder_group_filters" in crystal_keys
    assert "crystal.disorder_assembly_filters" in crystal_keys
    assert "crystal.disorder_assembly_choices" in crystal_keys
    assert "crystal.show_hidden_disorder_parts" in crystal_keys
    assert "crystal.selected_disorder_component" in crystal_keys
    assert "crystal_overlay.ellipsoid_style" in overlay_keys
    assert registry.get("crystal_overlay.ellipsoid_style").normalize("wireframe") == "wireframe"


def test_1_1_91_disorder_component_selection_and_hidden_parts() -> None:
    from molecule_editor.crystal.disorder_adp_ui import (
        build_disorder_component_options,
        build_disorder_visibility_plan,
        disorder_adp_roundtrip_metadata,
    )

    crystal = _crystal()
    records = crystal.sites_asym
    components = build_disorder_component_options(records)
    labels = {component.component_id for component in components}
    assert "assembly:A/group:1" in labels
    assert "assembly:A/group:2" in labels

    plan = build_disorder_visibility_plan(
        records,
        {
            "crystal.min_occupancy_filter": 0.5,
            "crystal.disorder_group_filters": ["1"],
            "crystal.disorder_assembly_filters": ["A"],
            "crystal.show_hidden_disorder_parts": True,
            "crystal.selected_disorder_component": "assembly:A/group:1",
            "crystal.major_occupancy_only": False,
        },
    )
    assert plan.keep_indices == (0,)
    assert plan.hidden_indices == (1, 2)
    assert plan.selected_indices == (0,)
    assert plan.hidden_records[0]["label"] == "C1B"

    roundtrip = disorder_adp_roundtrip_metadata(crystal)
    assert roundtrip["sites"][0]["label"] == "C1A"
    assert roundtrip["sites"][0]["disorder_group"] == "1"
    assert roundtrip["sites"][0]["uij"] is not None


def test_1_1_91_disorder_settings_use_resolver_and_writer_scopes() -> None:
    from molecule_editor.crystal.disorder_adp_ui import build_disorder_visibility_plan

    mol = build_display_molecule(_crystal(), "asymmetric")
    app_settings = AppSettings()
    runtime = GlobalRuntimeSettings.from_app_settings(app_settings, DEFAULT_SETTINGS_REGISTRY)
    writer = SettingsWriter(app_settings, runtime, DEFAULT_SETTINGS_REGISTRY)
    resolver = SettingsResolver(app_settings, runtime, DEFAULT_SETTINGS_REGISTRY)

    writer.write("crystal.min_occupancy_filter", 0.5, target=SettingsWriteTarget.RUNTIME)
    writer.write("crystal.disorder_group_filters", ["1"], target=SettingsWriteTarget.RUNTIME)
    runtime_values = resolver.resolve_section("crystal", mol)
    runtime_plan = build_disorder_visibility_plan(mol.metadata["crystal_instances"], runtime_values)
    assert runtime_plan.keep_indices == (0,)
    assert "structure_settings" not in mol.metadata or "crystal.disorder_group_filters" not in mol.metadata.get("structure_settings", {})

    writer.enable_structure_override_from_runtime(mol, "crystal", preserve_existing=False)
    writer.write("crystal.disorder_group_filters", ["2"], target=SettingsWriteTarget.STRUCTURE, molecule=mol)
    writer.write("crystal.min_occupancy_filter", 0.0, target=SettingsWriteTarget.STRUCTURE, molecule=mol)
    scoped_values = resolver.resolve_section("crystal", mol)
    scoped_plan = build_disorder_visibility_plan(mol.metadata["crystal_instances"], scoped_values)
    assert scoped_plan.keep_indices == (1,)
    assert StructureSettingsProfile(mol, DEFAULT_SETTINGS_REGISTRY).get_section_scope("crystal") is SettingScope.STRUCTURE


def test_1_1_91_cif_roundtrip_metadata_survives_crystal_view_rebuild() -> None:
    from molecule_editor.crystal.disorder_adp_ui import apply_disorder_adp_roundtrip_metadata

    crystal = _crystal()
    mol = build_display_molecule(crystal, "asymmetric")
    apply_disorder_adp_roundtrip_metadata(mol, crystal)
    before = mol.metadata["cif_roundtrip_metadata"]["sites"][0]

    apply_crystal_view_to_molecule(mol, "unit_cell")

    assert mol.metadata["cif_roundtrip_metadata"]["sites"][0] == before
    assert mol.metadata["cif_roundtrip_metadata"]["sites"][1]["occupancy"] == 0.4


def test_disorder_assembly_choices_use_scoped_settings_and_invalidate_geometry() -> None:
    from molecule_editor.settings.cache_keys import _disorder_signature_from_metadata
    from molecule_editor.crystal.disorder_adp_ui import build_disorder_visibility_plan

    mol = build_display_molecule(_crystal(), "asymmetric")
    settings = AppSettings()
    runtime = GlobalRuntimeSettings.from_app_settings(settings, DEFAULT_SETTINGS_REGISTRY)
    writer = SettingsWriter(settings, runtime, DEFAULT_SETTINGS_REGISTRY)
    resolver = SettingsResolver(settings, runtime, DEFAULT_SETTINGS_REGISTRY)
    before = _disorder_signature_from_metadata(mol)
    writer.write("crystal.disorder_assembly_choices", {"A": "2"}, target=SettingsWriteTarget.RUNTIME)
    values = resolver.resolve_section("crystal", mol)
    plan = build_disorder_visibility_plan(mol.metadata["crystal_instances"], values)
    assert plan.keep_indices == (1, 2)
    assert before != _disorder_signature_from_metadata(mol, values)


def test_disorder_picker_selects_independent_groups_and_exposes_unresolved_choices() -> None:
    from PySide6 import QtCore, QtTest, QtWidgets
    from tests.qt_test_utils import make_qt_app
    from molecule_editor.crystal.disorder_adp_ui import build_disorder_component_options
    from molecule_editor.gui.crystal.disorder_dialogs import CrystalDisorderDialogsMixin

    app = make_qt_app()
    mixin = CrystalDisorderDialogsMixin()
    parent = QtWidgets.QWidget()
    records = [
        {"disorder_assembly": assembly, "disorder_group": group, "occupancy": 0.5}
        for assembly in ("A", "B") for group in ("1", "2")
    ]
    combos = mixin._make_disorder_assembly_choices(parent, build_disorder_component_options(records), {"missing": "3"})
    for assembly, group in (("A", "2"), ("B", "1")):
        combo = combos[assembly]
        combo.setFocus()
        QtTest.QTest.keyClick(combo, QtCore.Qt.Key.Key_Home)
        for _ in range(combo.findData(group)):
            QtTest.QTest.keyClick(combo, QtCore.Qt.Key.Key_Down)
    assert mixin._disorder_assembly_choices(combos) == {"A": "2", "B": "1", "missing": "3"}
    assert "未解決" in combos["missing"].currentText()
    parent.close()
    app.processEvents()
