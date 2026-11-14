from molecule_editor.config.ui_state import (
    UIState,
    clear_window_layout_state,
    clear_workspace_state,
    load_ui_state,
    save_ui_state,
    set_last_file_dialog_directory,
)


def test_ui_state_roundtrip_keeps_workspace_and_window_data_outside_preferences(tmp_path):
    path = tmp_path / "ui_state.json"
    state = UIState(
        last_file_dialog_directory=str(tmp_path),
        last_workspace_mode="crystal",
        window_geometry="geometry64",
        window_state="state64",
        main_splitter_sizes=(320, 1100),
        left_splitter_sizes=(500, 40, 34, 220),
        active_tab_index=2,
    )
    save_ui_state(state, path)
    assert load_ui_state(path) == state


def test_file_dialog_history_update_does_not_clobber_window_state(tmp_path):
    path = tmp_path / "ui_state.json"
    original = UIState(
        last_workspace_mode="calculation_result",
        window_geometry="geometry64",
        window_state="state64",
        main_splitter_sizes=(300, 900),
        left_splitter_sizes=(450, 40, 34, 180),
        active_tab_index=3,
    )
    save_ui_state(original, path)
    folder = tmp_path / "files"
    folder.mkdir()
    set_last_file_dialog_directory(folder, path)
    loaded = load_ui_state(path)
    assert loaded.last_file_dialog_directory == str(folder)
    assert loaded.last_workspace_mode == original.last_workspace_mode
    assert loaded.window_geometry == original.window_geometry
    assert loaded.window_state == original.window_state
    assert loaded.main_splitter_sizes == original.main_splitter_sizes
    assert loaded.left_splitter_sizes == original.left_splitter_sizes
    assert loaded.active_tab_index == original.active_tab_index


def test_window_and_workspace_reset_preserve_shared_file_dialog_history(tmp_path):
    path = tmp_path / "ui_state.json"
    folder = tmp_path / "files"
    folder.mkdir()
    save_ui_state(UIState(
        last_file_dialog_directory=str(folder),
        last_workspace_mode="crystal",
        window_geometry="geometry64",
        window_state="state64",
        main_splitter_sizes=(1, 2),
        left_splitter_sizes=(3, 4),
        active_tab_index=2,
    ), path)
    clear_window_layout_state(path)
    intermediate = load_ui_state(path)
    assert intermediate.last_file_dialog_directory == str(folder)
    assert intermediate.last_workspace_mode == "crystal"
    assert intermediate.window_geometry == ""
    assert intermediate.window_state == ""
    assert intermediate.main_splitter_sizes == ()
    assert intermediate.left_splitter_sizes == ()
    clear_workspace_state(path)
    final = load_ui_state(path)
    assert final.last_file_dialog_directory == str(folder)
    assert final.last_workspace_mode == ""
    assert final.active_tab_index == 0
