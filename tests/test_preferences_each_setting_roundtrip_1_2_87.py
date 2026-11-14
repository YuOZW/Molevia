from __future__ import annotations

from dataclasses import fields, replace

import pytest

from molecule_editor.core.preferences import MoleviaPreferences, load_preferences, save_preferences

# Valid, non-default examples for every canonical persistent leaf field. The
# Advanced volume warning is a compatibility mirror and is verified separately.
CASES = {
    "general": {
        "vtk_prewarm_policy": "never", "remember_workspace_mode": False, "remember_window_layout": False,
    },
    "file_loading": {
        "read_intermediate_geometries": False, "infer_weak_bonds": False, "keep_pdb_residue_info": False,
        "keep_sdf_properties": False, "cif_disorder_mode": "all",
    },
    "visual": {
        "display_mode": "CPK", "color_mode": "Monochrome", "style_mode": "Matte",
        "bond_order_display_mode": "Single", "auto_bond_order_inference": "off",
        "camera_projection_mode": "Orthographic", "outline_emphasis_enabled": True,
        "view_camera_policy": "shared_zoom", "rotation_sensitivity": 6.5, "rotation_mouse_button": "left", "wheel_zoom_factor": 1.25,
        "atom_label_mode": "element", "visual_preset": "publication",
    },
    "builder": {
        "template_path": "templates/custom", "element_config_path": "elements.json", "quick_clean_refinement": "mmff",
    },
    "crystal_display": {
        "default_packing_mode": "packing_2x2x2", "show_cell_frame": False, "color_by_molecule": True,
        "occupancy_threshold": 0.75, "adp_probability": 90, "adp_style": "translucent",
        "void_probe_radius": 1.7, "xrd_wavelength": 0.71073, "interaction_dock_visible": True,
        "interaction_dock_area": "left", "interaction_dock_width": 777, "interaction_dock_preset": "custom",
        "interaction_dock_show_labels": False,
    },
    "visual_output": {
        "startup_visual_preset": "publication", "image_scale": 5, "transparent_background": True,
        "rotation_frame_count": 72, "rotation_prefix": "spin",
    },
    "shortcuts": {"overrides": {"file.open": "Ctrl+Alt+O"}},
    "program_paths": {
        "gaussian_command": "g16-custom", "formchk_command": "formchk-custom", "cubegen_command": "cubegen-custom",
        "xtb_command": "xtb-custom", "psi4_command": "psi4-custom", "lammps_command": "lmp-custom",
    },
    "remote_defaults": {
        "profile_id": "cluster-a", "scheduler": "pbs", "queue": "short", "walltime": "02:30:00",
        "ncores": 16, "memory": "32GB",
    },
    "volume_defaults": {
        "grid_spacing": 0.15, "isovalue": 0.035, "memory_warning_mib": 2048, "prefer_program_esp_cube": False,
    },
}

PARAMS = [(section, field_name, value) for section, values in CASES.items() for field_name, value in values.items()]


def test_case_matrix_covers_every_canonical_persistent_leaf() -> None:
    prefs = MoleviaPreferences()
    expected = set(CASES)
    actual = {
        field.name for field in fields(MoleviaPreferences)
        if field.name not in {"schema_version", "dock_layout", "advanced"}
    }
    assert expected == actual
    for section, values in CASES.items():
        actual_fields = {field.name for field in fields(type(getattr(prefs, section)))}
        assert set(values) == actual_fields


@pytest.mark.parametrize("section,field_name,value", PARAMS, ids=lambda value: str(value))
def test_each_setting_changes_alone_and_roundtrips(tmp_path, section: str, field_name: str, value) -> None:
    baseline = MoleviaPreferences().normalized()
    section_value = replace(getattr(baseline, section), **{field_name: value})
    changed = replace(baseline, **{section: section_value}).normalized()

    path = tmp_path / "preferences.json"
    save_preferences(path, changed)
    reloaded = load_preferences(path)
    assert reloaded == changed

    for candidate_section in CASES:
        before = getattr(baseline, candidate_section)
        after = getattr(reloaded, candidate_section)
        if candidate_section != section:
            assert after == before
            continue
        expected_section = getattr(changed, section)
        for leaf in fields(type(after)):
            if leaf.name == field_name:
                assert getattr(after, leaf.name) == getattr(expected_section, leaf.name)
            else:
                assert getattr(after, leaf.name) == getattr(before, leaf.name)


def test_volume_warning_updates_advanced_compatibility_mirror() -> None:
    prefs = replace(
        MoleviaPreferences(),
        volume_defaults=replace(MoleviaPreferences().volume_defaults, memory_warning_mib=4096),
    ).normalized()
    assert prefs.volume_defaults.memory_warning_mib == 4096
    assert prefs.advanced.volume_memory_warning_mib == 4096
