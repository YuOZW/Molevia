from __future__ import annotations

from PySide6 import QtWidgets

from molecule_editor.config.constants import (
    ATOM_LABEL_MODE_LABELS,
    BOND_ORDER_DISPLAY_MODE_LABELS,
    BOND_ORDER_DISPLAY_MODES,
    CAMERA_PROJECTION_MODES,
    COLOR_MODE_LABELS,
    COLOR_MODES,
    CRYSTAL_VIEW_LABELS,
    DISPLAY_MODE_LABELS,
    DISPLAY_MODES,
    STYLE_MODE_LABELS,
    STYLE_MODES,
)


def create_main_window_menus(self) -> None:
    file_menu = self.menuBar().addMenu("ファイル")
    file_menu.addAction(self.new_action)
    file_menu.addAction(self.open_action)
    file_menu.addSeparator()
    file_menu.addAction(self.save_action)
    file_menu.addAction(self.save_as_action)
    file_menu.addAction(self.save_image_action)
    export_menu = file_menu.addMenu("書き出し")
    export_menu.addAction(self.save_image_action)
    export_menu.addAction(self.copy_image_action)
    export_menu.addAction(self.copy_transparent_image_action)
    export_menu.addAction(self.export_rotation_frames_action)
    export_menu.addSeparator()
    export_menu.addAction(self.export_report_action)
    export_menu.addAction(self.export_atoms_csv_action)
    export_menu.addAction(self.export_bonds_csv_action)
    export_menu.addAction(self.export_measurements_csv_action)
    export_menu.addSeparator()
    export_menu.addAction(self.export_crystal_interactions_csv_action)
    export_menu.addAction(self.export_publication_crystal_figure_action)
    export_menu.addAction(self.export_overlay_rmsd_csv_action)
    file_menu.addSeparator()
    file_menu.addAction(self.clear_open_files_action)
    file_menu.addSeparator()
    file_menu.addAction(self.quit_action)

    edit_menu = self.menuBar().addMenu("編集")
    edit_menu.addAction(self.undo_action)
    edit_menu.addAction(self.redo_action)
    edit_menu.addSeparator()
    edit_menu.addAction(self.clear_selection_action)
    edit_menu.addAction(self.select_all_action)
    edit_menu.addAction(self.invert_selection_action)
    edit_menu.addAction(self.delete_atoms_action)
    edit_menu.addSeparator()
    edit_menu.addAction(self.change_bond_action)
    edit_menu.addAction(self.infer_bond_orders_action)
    edit_menu.addAction(self.change_angle_action)
    edit_menu.addAction(self.change_dihedral_action)
    edit_menu.addSeparator()
    edit_menu.addAction(self.select_component_action)
    edit_menu.addAction(self.translate_selected_action)
    edit_menu.addAction(self.rotate_selected_action)
    edit_menu.addAction(self.rotate_bond_axis_action)
    edit_menu.addSeparator()
    edit_menu.addAction(self.load_element_config_action)

    view_menu = self.menuBar().addMenu("表示")
    view_menu.addAction(self.center_view_action)
    preset_menu = view_menu.addMenu("表示プリセット")
    preset_menu.addAction(self.visual_preset_gaussview_action)
    preset_menu.addAction(self.visual_preset_chemcraft_action)
    preset_menu.addAction(self.visual_preset_mercury_action)
    preset_menu.addAction(self.visual_preset_publication_action)
    view_menu.addSeparator()

    self.model_group = self._add_radio_submenu(
        view_menu,
        "モデルの選択",
        DISPLAY_MODES,
        DISPLAY_MODE_LABELS,
        self.view.display_mode,
        self._set_display_mode,
    )
    self.style_group = self._add_radio_submenu(
        view_menu,
        "スタイルの選択",
        STYLE_MODES,
        STYLE_MODE_LABELS,
        self.view.style_mode,
        self._set_style_mode,
    )
    self.bond_order_display_group = self._add_radio_submenu(
        view_menu,
        "結合スタイルの選択",
        BOND_ORDER_DISPLAY_MODES,
        BOND_ORDER_DISPLAY_MODE_LABELS,
        self.view.bond_order_display_mode,
        self._set_bond_order_display_mode,
    )
    self.color_group = self._add_radio_submenu(
        view_menu,
        "カラーの選択",
        COLOR_MODES,
        COLOR_MODE_LABELS,
        self.view.color_mode,
        self._set_color_mode,
    )

    view_menu.addAction(self.outline_emphasis_action)
    view_menu.addAction(self.large_scene_full_quality_action)
    view_menu.addSeparator()

    self.label_group = self._add_radio_submenu(
        view_menu,
        "ラベル",
        list(ATOM_LABEL_MODE_LABELS.keys()),
        ATOM_LABEL_MODE_LABELS,
        self.view.atom_label_mode,
        self._set_atom_label_mode,
    )
    view_menu.addSeparator()
    camera_menu = view_menu.addMenu("カメラ投影")
    for mode in CAMERA_PROJECTION_MODES:
        camera_menu.addAction(self.camera_projection_actions[mode])
    view_menu.addAction(self.axes_action)

    tools_menu = self.menuBar().addMenu("ツール")
    tools_menu.addAction(self.mo_analysis_action)
    tools_menu.addAction(self.surface_map_action)
    tools_menu.addAction(self.volume_manager_action)
    tools_menu.addAction(self.cube_math_action)
    tools_menu.addAction(self.volume_slice_action)
    tools_menu.addAction(self.calculation_setup_action)
    tools_menu.addAction(self.job_dashboard_action)
    tools_menu.addAction(self.result_dashboard_action)
    tools_menu.addAction(self.trajectory_viewer_action)
    tools_menu.addSeparator()
    tools_menu.addAction(self.quick_clean_action)
    tools_menu.addAction(self.quick_clean_settings_action)
    build_tools_menu = tools_menu.addMenu("分子構築補助")
    build_tools_menu.addAction(self.add_missing_hydrogens_action)
    build_tools_menu.addAction(self.relayout_hydrogens_action)
    build_tools_menu.addSeparator()
    build_tools_menu.addAction(self.generate_3d_action)
    build_tools_menu.addAction(self.conformer_search_action)
    tools_menu.addAction(self.structure_builder_action)
    tools_menu.addSeparator()
    compare_menu = tools_menu.addMenu("構造比較・重ね合わせ")
    compare_menu.addAction(self.overlay_structures_action)
    compare_menu.addAction(self.manual_overlay_action)
    compare_menu.addAction(self.multi_structure_scene_action)
    compare_menu.addSeparator()
    compare_menu.addAction(self.overlay_manager_action)
    compare_menu.addAction(self.overlay_report_action)
    compare_menu.addAction(self.overlay_difference_vectors_action)
    compare_menu.addAction(self.extract_overlay_as_molecule_action)

    crystal_menu = self.menuBar().addMenu("結晶")
    self.crystal_menu = crystal_menu
    crystal_menu.addAction(self.crystal_packing_display_action)
    packing_preset_menu = crystal_menu.addMenu("Packingプリセット")
    packing_preset_menu.addAction(self.crystal_packing_3x3x3_action)
    packing_preset_menu.addAction(self.crystal_shell_grow_action)
    packing_preset_menu.addSeparator()
    packing_preset_menu.addAction(self.crystal_save_packing_state_action)
    packing_preset_menu.addAction(self.crystal_restore_packing_state_action)
    view_axis_menu = crystal_menu.addMenu("軸方向から表示")
    view_axis_menu.addAction(self.crystal_view_along_a_action)
    view_axis_menu.addAction(self.crystal_view_along_b_action)
    view_axis_menu.addAction(self.crystal_view_along_c_action)
    crystal_view_menu = crystal_menu.addMenu("表示モード")
    self.crystal_view_menu = crystal_view_menu
    for mode in CRYSTAL_VIEW_LABELS:
        action = self.crystal_view_actions.get(mode)
        if action is not None:
            crystal_view_menu.addAction(action)
    crystal_menu.addSeparator()
    crystal_menu.addAction(self.crystal_cell_frame_action)
    crystal_menu.addAction(self.crystal_color_by_molecule_action)
    crystal_menu.addAction(self.crystal_disorder_action)
    crystal_menu.addAction(self.crystal_read_warnings_action)
    crystal_menu.addAction(self.crystal_metadata_action)
    crystal_menu.addAction(self.crystal_slice_action)
    crystal_menu.addSeparator()
    crystal_menu.addAction(self.crystal_complete_selected_molecule_action)
    crystal_menu.addAction(self.crystal_selected_environment_action)
    crystal_menu.addSeparator()
    interactions_menu = crystal_menu.addMenu("相互作用")
    interactions_menu.addAction(self.crystal_hbond_action)
    interactions_menu.addAction(self.crystal_short_contact_action)
    interactions_menu.addAction(self.crystal_halogen_bond_action)
    interactions_menu.addAction(self.crystal_pi_action)
    interactions_menu.addAction(self.crystal_ch_pi_action)
    interactions_menu.addSeparator()
    interactions_menu.addAction(self.crystal_custom_contact_action)
    interactions_menu.addAction(self.crystal_clear_custom_contact_action)
    interactions_menu.addAction(self.crystal_contact_grow_action)
    interactions_menu.addSeparator()
    interactions_menu.addAction(self.crystal_interaction_table_action)
    interactions_menu.addAction(self.crystal_interaction_explorer_action)
    interactions_menu.addAction(self.crystal_interaction_dock_action)
    interactions_menu.addAction(self.crystal_interaction_network_action)
    interactions_menu.addAction(self.crystal_graph_set_action)
    interactions_menu.addAction(self.crystal_motif_search_action)
    crystal_menu.addSeparator()
    analysis_menu = crystal_menu.addMenu("解析表示")
    analysis_menu.addAction(self.crystal_ellipsoid_action)
    analysis_menu.addAction(self.crystal_ellipsoid_settings_action)
    analysis_menu.addAction(self.crystal_miller_plane_action)
    analysis_menu.addAction(self.crystal_clear_miller_plane_action)
    analysis_menu.addAction(self.crystal_void_action)
    analysis_menu.addAction(self.crystal_void_settings_action)
    analysis_menu.addAction(self.crystal_polyhedra_action)
    analysis_menu.addSeparator()
    analysis_menu.addAction(self.crystal_periodic_measure_action)
    analysis_menu.addAction(self.crystal_xrd_action)
    analysis_menu.addAction(self.crystal_packing_compare_action)
    analysis_menu.addAction(self.crystal_morphology_action)
    crystal_menu.addSeparator()
    crystal_menu.addAction(self.extract_selected_crystal_molecule_action)
    crystal_menu.addAction(self.extract_displayed_crystal_action)

    help_menu = self.menuBar().addMenu("ヘルプ")
    help_menu.addAction(self.show_manual_action)
    help_menu.addAction(self.help_quick_start_action)
    help_menu.addAction(self.help_shortcuts_reference_action)
    help_menu.addSeparator()
    tutorial_menu = help_menu.addMenu("チュートリアル")
    tutorial_menu.addAction(self.help_molecule_editing_action)
    tutorial_menu.addAction(self.help_calculation_setup_action)
    tutorial_menu.addAction(self.help_gaussian_results_action)
    tutorial_menu.addAction(self.help_remote_gaussian_action)
    tutorial_menu.addAction(self.help_xtb_action)
    tutorial_menu.addAction(self.help_psi4_action)
    tutorial_menu.addAction(self.help_lammps_action)
    tutorial_menu.addAction(self.help_cube_esp_action)
    tutorial_menu.addAction(self.help_crystal_contacts_action)
    tutorial_menu.addAction(self.help_workflow_help_action)
    help_menu.addSeparator()
    help_menu.addAction(self.help_troubleshooting_action)
    help_menu.addAction(self.help_beta_limitations_action)
    help_menu.addAction(self.support_diagnostics_action)
    help_menu.addSeparator()
    help_menu.addAction(self.release_notes_action)
    help_menu.addAction(self.license_info_action)
    help_menu.addSeparator()
    help_menu.addAction(self.about_action)

    # Opening native/Qt menus can leave the VTK interactor with stale
    # button/last-position state.  Reset before and after menus so the next
    # molecule drag starts from the actual press position.
    self.menuBar().installEventFilter(self)
    for menu in self.menuBar().findChildren(QtWidgets.QMenu):
        menu.aboutToShow.connect(self._reset_view_interaction_after_menu)
        menu.aboutToHide.connect(self._reset_view_interaction_after_menu)
        menu.installEventFilter(self)
