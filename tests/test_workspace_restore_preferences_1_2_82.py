from molecule_editor.core.preferences import GeneralPreferences, MoleviaPreferences


def test_workspace_and_window_restore_are_user_preferences_not_runtime_identity():
    prefs = MoleviaPreferences()
    assert prefs.general.remember_workspace_mode is True
    assert prefs.general.remember_window_layout is True
    payload = prefs.to_dict()
    assert "last_workspace_mode" not in payload["general"]
    assert "window_geometry" not in payload["general"]
    assert "active_tab_index" not in payload["general"]


def test_general_preferences_roundtrip_preserves_restore_choices():
    prefs = MoleviaPreferences.from_dict({
        "schema_version": 3,
        "general": {
            "vtk_prewarm_policy": "never",
            "remember_workspace_mode": False,
            "remember_window_layout": False,
        },
    })
    assert prefs.general == GeneralPreferences(
        vtk_prewarm_policy="never",
        remember_workspace_mode=False,
        remember_window_layout=False,
    )
