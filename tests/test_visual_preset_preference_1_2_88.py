from molecule_editor.core.preferences import VisualPreferences
from molecule_editor.core.visual_presets import visual_preferences_for_preset


def test_visual_preset_maps_persisted_visual_fields() -> None:
    base = VisualPreferences(
        camera_projection_mode="Orthographic",
        rotation_sensitivity=7.0,
        wheel_zoom_factor=1.2,
        view_camera_policy="global",
        auto_bond_order_inference="off",
    )
    updated = visual_preferences_for_preset(base, "publication")
    assert updated.visual_preset == "publication"
    assert updated.style_mode == "Matte"
    assert updated.outline_emphasis_enabled is True
    assert updated.camera_projection_mode == "Orthographic"
    assert updated.rotation_sensitivity == 7.0
    assert updated.wheel_zoom_factor == 1.2
    assert updated.view_camera_policy == "global"
    assert updated.auto_bond_order_inference == "off"
