from __future__ import annotations

from typing import Dict

from PySide6 import QtGui

from molecule_editor.config.constants import (
    CAMERA_PROJECTION_LABELS,
    CAMERA_PROJECTION_MODES,
    CRYSTAL_VIEW_LABELS,
)


def create_main_window_actions(self) -> None:
    self.new_action = QtGui.QAction("新規ファイル", self)
    self.new_action.setShortcut(QtGui.QKeySequence.New)
    self.new_action.triggered.connect(self.new_file)

    self.open_action = QtGui.QAction("ファイルを開く...", self)
    self.open_action.setShortcut(QtGui.QKeySequence.Open)
    self.open_action.triggered.connect(self.open_files)

    self.save_action = QtGui.QAction("上書き保存", self)
    self.save_action.setShortcut(QtGui.QKeySequence.Save)
    self.save_action.triggered.connect(self.save_current)

    self.save_as_action = QtGui.QAction("名前を付けて保存...", self)
    self.save_as_action.setShortcut(QtGui.QKeySequence.SaveAs)
    self.save_as_action.triggered.connect(self.save_current_as)

    self.save_crystal_scene_action = QtGui.QAction("結晶シーンを保存...", self)
    self.save_crystal_scene_action.triggered.connect(self.save_crystal_scene_as)

    self.save_image_action = QtGui.QAction("画像として保存...", self)
    self.save_image_action.triggered.connect(self.save_image_dialog)

    self.copy_image_action = QtGui.QAction("画像をコピー", self)
    self.copy_image_action.triggered.connect(self.copy_image_to_clipboard)

    self.copy_transparent_image_action = QtGui.QAction("透明背景画像をコピー", self)
    self.copy_transparent_image_action.triggered.connect(lambda: self.copy_image_to_clipboard(transparent=True))

    self.export_report_action = QtGui.QAction("レポートを書き出し...", self)
    self.export_report_action.triggered.connect(self.export_current_report)

    self.export_atoms_csv_action = QtGui.QAction("原子表CSVを書き出し...", self)
    self.export_atoms_csv_action.triggered.connect(self.export_atoms_csv)

    self.export_bonds_csv_action = QtGui.QAction("結合表CSVを書き出し...", self)
    self.export_bonds_csv_action.triggered.connect(self.export_bonds_csv)

    self.export_measurements_csv_action = QtGui.QAction("選択測定CSVを書き出し...", self)
    self.export_measurements_csv_action.triggered.connect(self.export_selected_measurements_csv)

    self.export_crystal_interactions_csv_action = QtGui.QAction("結晶相互作用CSVを書き出し...", self)
    self.export_crystal_interactions_csv_action.triggered.connect(self.export_crystal_interactions_csv)

    self.export_publication_crystal_figure_action = QtGui.QAction("結晶図を書き出し...", self)
    self.export_publication_crystal_figure_action.setToolTip("透明背景・高解像度・結晶図用ラベル設定で PNG/SVG を書き出します。")
    self.export_publication_crystal_figure_action.triggered.connect(self.export_publication_crystal_figure_dialog)

    self.export_overlay_rmsd_csv_action = QtGui.QAction("重ね合わせRMSD CSVを書き出し...", self)
    self.export_overlay_rmsd_csv_action.triggered.connect(self.export_overlay_rmsd_csv)

    self.export_rotation_frames_action = QtGui.QAction("回転フレームを書き出し...", self)
    self.export_rotation_frames_action.triggered.connect(self.export_rotation_frames_dialog)

    self.edit_mode_action = QtGui.QAction("編集モード", self)
    self.edit_mode_action.setCheckable(True)
    self.edit_mode_action.toggled.connect(self._set_edit_mode)

    self.build_mode_action = QtGui.QAction("構築モード", self)
    self.build_mode_action.setCheckable(True)
    self.build_mode_action.toggled.connect(self._set_build_mode)

    self.builder_delete_atom_action = QtGui.QAction("原子削除", self)
    self.builder_delete_atom_action.setCheckable(True)
    self.builder_delete_atom_action.setToolTip("構造ビルダーの原子削除ツールを有効にします。")
    self.builder_delete_atom_action.triggered.connect(lambda _checked=False: self.activate_structure_builder_tool("delete_atom"))

    self.builder_valence_up_action = QtGui.QAction("価数アップ", self)
    self.builder_valence_up_action.setCheckable(True)
    self.builder_valence_up_action.setToolTip("構造ビルダーの価数アップツールを有効にします。")
    self.builder_valence_up_action.triggered.connect(lambda _checked=False: self.activate_structure_builder_tool("add_hydrogen"))

    self.builder_valence_down_action = QtGui.QAction("価数ダウン", self)
    self.builder_valence_down_action.setCheckable(True)
    self.builder_valence_down_action.setToolTip("構造ビルダーの価数ダウンツールを有効にします。")
    self.builder_valence_down_action.triggered.connect(lambda _checked=False: self.activate_structure_builder_tool("remove_hydrogen"))

    self.quick_clean_action = QtGui.QAction("クイッククリーニング", self)
    self.quick_clean_action.setToolTip(
        "内蔵クイッククリーニング後、環境設定で選択したrefinementを必要に応じて実行します。"
    )
    self.quick_clean_action.triggered.connect(self.quick_clean_current_molecule)

    self.quick_clean_settings_action = QtGui.QAction("クイッククリーニング設定...", self)
    self.quick_clean_settings_action.setToolTip("対象範囲、固定原子、UFF/MMFF refinement を指定してクリーニングします。")
    self.quick_clean_settings_action.triggered.connect(self.quick_clean_settings_dialog)

    self.add_missing_hydrogens_action = QtGui.QAction("水素を補完", self)
    self.add_missing_hydrogens_action.setToolTip("単純な標準原子価に基づいて不足している明示水素を追加します。")
    self.add_missing_hydrogens_action.triggered.connect(self.add_missing_hydrogens_current_molecule)

    self.relayout_hydrogens_action = QtGui.QAction("水素のみ再配置", self)
    self.relayout_hydrogens_action.setToolTip("既存の末端水素を重原子周りに再配置します。原子数は変えません。")
    self.relayout_hydrogens_action.triggered.connect(self.relayout_hydrogens_current_molecule)

    self.generate_3d_action = QtGui.QAction("RDKit ETKDGで3D構造生成", self)
    self.generate_3d_action.setToolTip("現在の原子・結合グラフからRDKit ETKDGで3D座標を生成します。")
    self.generate_3d_action.triggered.connect(self.generate_3d_current_molecule)

    self.conformer_search_action = QtGui.QAction("コンフォマー生成...", self)
    self.conformer_search_action.setToolTip("RDKit ETKDGで複数配座を生成し、UFF/MMFFで最低エネルギー配座を選びます。")
    self.conformer_search_action.triggered.connect(self.conformer_search_dialog)

    self.clear_open_files_action = QtGui.QAction("開いているファイルをクリア", self)
    self.clear_open_files_action.triggered.connect(self.clear_open_files)

    self.quit_action = QtGui.QAction("終了", self)
    self.quit_action.setShortcut(QtGui.QKeySequence.Quit)
    self.quit_action.triggered.connect(self.close)

    # Undo/Redo shortcuts are handled centrally in eventFilter/keyPressEvent.
    # Keeping Ctrl+Z/Ctrl+Y as QAction shortcuts can conflict with dialog-level
    # handlers and editable widgets, causing Qt to report:
    # "QAction::event: Ambiguous shortcut overload: Ctrl+Z".
    # The tab text below preserves the shortcut hint in the menu without
    # registering another QAction shortcut with Qt's shortcut map.
    self.undo_action = QtGui.QAction("元に戻す\tCtrl+Z", self)
    self.undo_action.triggered.connect(self.undo)

    self.redo_action = QtGui.QAction("やり直し\tCtrl+Y", self)
    self.redo_action.triggered.connect(self.redo)

    self.clear_selection_action = QtGui.QAction("選択を解除", self)
    self.clear_selection_action.triggered.connect(self.view.clear_selection)

    self.select_all_action = QtGui.QAction("全原子を選択", self)
    self.select_all_action.setShortcut(QtGui.QKeySequence())
    self.select_all_action.triggered.connect(self.view.select_all_atoms)

    self.invert_selection_action = QtGui.QAction("選択を反転", self)
    self.invert_selection_action.triggered.connect(self.view.invert_selection)

    self.delete_atoms_action = QtGui.QAction("選択原子を削除", self)
    self.delete_atoms_action.setShortcut(QtGui.QKeySequence.Delete)
    self.delete_atoms_action.triggered.connect(self.delete_selected_atoms)

    self.change_bond_action = QtGui.QAction("結合を変更...", self)
    self.change_bond_action.setShortcut(QtGui.QKeySequence("Ctrl+B"))
    self.change_bond_action.triggered.connect(self.change_selected_bond_order)

    self.infer_bond_orders_action = QtGui.QAction("結合次数を自動判定...", self)
    self.infer_bond_orders_action.setToolTip("現在の結合次数を距離と原子価制約から再推定します。")
    self.infer_bond_orders_action.triggered.connect(self.infer_bond_orders_current_molecule)

    self.change_distance_action = QtGui.QAction("結合長を変更...", self)
    self.change_distance_action.triggered.connect(self.change_distance_dialog)

    self.change_angle_action = QtGui.QAction("結合角を変更...", self)
    self.change_angle_action.setShortcut(QtGui.QKeySequence("Ctrl+A"))
    self.change_angle_action.triggered.connect(self.change_angle_dialog)

    self.change_dihedral_action = QtGui.QAction("二面角を変更...", self)
    self.change_dihedral_action.setShortcut(QtGui.QKeySequence("Ctrl+D"))
    self.change_dihedral_action.triggered.connect(self.change_dihedral_dialog)

    self.select_component_action = QtGui.QAction("原子が属する分子全体を選択", self)
    self.select_component_action.triggered.connect(self.select_component_from_current_selection)

    self.translate_selected_action = QtGui.QAction("選択原子を並進...", self)
    self.translate_selected_action.triggered.connect(self.translate_selected_atoms_dialog)

    self.rotate_selected_action = QtGui.QAction("選択原子を回転...", self)
    self.rotate_selected_action.triggered.connect(self.rotate_selected_atoms_dialog)

    self.rotate_bond_axis_action = QtGui.QAction("結合軸まわりに回転...", self)
    self.rotate_bond_axis_action.triggered.connect(self.rotate_selected_fragment_around_bond_dialog)

    self.axes_action = QtGui.QAction("軸の表示", self)
    self.axes_action.setCheckable(True)
    self.axes_action.setChecked(True)
    self.axes_action.toggled.connect(self.view.set_axes_visible)

    self.camera_projection_actions: Dict[str, QtGui.QAction] = {}
    self.camera_projection_group = QtGui.QActionGroup(self)
    self.camera_projection_group.setExclusive(True)
    for mode in CAMERA_PROJECTION_MODES:
        action = QtGui.QAction(CAMERA_PROJECTION_LABELS[mode], self)
        action.setCheckable(True)
        action.setData(mode)
        if mode == self.view.camera_projection_mode:
            action.setChecked(True)
        action.triggered.connect(lambda checked=False, v=mode: self._set_camera_projection_mode(v))
        self.camera_projection_group.addAction(action)
        self.camera_projection_actions[mode] = action

    self.center_view_action = QtGui.QAction("中心に移動", self)
    self.center_view_action.triggered.connect(self.view.center_on_molecule)

    self.outline_emphasis_action = QtGui.QAction("輪郭の強調", self)
    self.outline_emphasis_action.setCheckable(True)
    self.outline_emphasis_action.setChecked(self.view.outline_emphasis_enabled)
    self.outline_emphasis_action.toggled.connect(self._set_outline_emphasis_enabled)

    self.large_scene_full_quality_action = QtGui.QAction("巨大構造を高品質で再描画", self)
    self.large_scene_full_quality_action.setToolTip("巨大構造の軽量previewを解除し、現在の表示設定で再描画します。")
    self.large_scene_full_quality_action.triggered.connect(lambda _checked=False: self.view.set_large_scene_full_quality(True))

    self.mo_analysis_action = QtGui.QAction("分子軌道解析...", self)
    self.mo_analysis_action.triggered.connect(self.show_mo_analysis_window)

    self.surface_map_action = QtGui.QAction("Cube/ESP/表面解析...", self)
    self.surface_map_action.triggered.connect(self.show_surface_map_window)

    self.volume_manager_action = QtGui.QAction("ボリューム／グリッド管理...", self)
    self.volume_manager_action.triggered.connect(self.show_volume_manager_window)

    self.cube_math_action = QtGui.QAction("Cube演算...", self)
    self.cube_math_action.triggered.connect(self.show_cube_math_window)

    self.volume_slice_action = QtGui.QAction("ボリュームスライス／等高線...", self)
    self.volume_slice_action.triggered.connect(self.show_volume_slice_window)

    self.calculation_setup_action = QtGui.QAction("計算をセットアップ", self)
    self.calculation_setup_action.triggered.connect(self.show_calculation_setup_window)

    self.job_dashboard_action = QtGui.QAction("リモートジョブダッシュボード...", self)
    self.job_dashboard_action.triggered.connect(self.show_job_dashboard_window)

    self.result_dashboard_action = QtGui.QAction("統合結果ダッシュボード...", self)
    self.result_dashboard_action.triggered.connect(self.show_result_dashboard_window)

    self.trajectory_viewer_action = QtGui.QAction("トラジェクトリビューア...", self)
    self.trajectory_viewer_action.triggered.connect(self.show_trajectory_viewer_window)

    self.structure_builder_action = QtGui.QAction("構造ビルダー", self)
    self.structure_builder_action.triggered.connect(self.show_structure_builder)

    # Keep these internal actions for compatibility with older settings and
    # tests, but do not expose the old display-range selector in the UI.
    # Users now change finite crystal packing via the Packing display dialog.
    self.crystal_view_actions: Dict[str, QtGui.QAction] = {}
    self.crystal_view_group = QtGui.QActionGroup(self)
    self.crystal_view_group.setExclusive(True)
    for mode, label in CRYSTAL_VIEW_LABELS.items():
        action = QtGui.QAction(label, self)
        action.setCheckable(True)
        action.setData(mode)
        action.triggered.connect(lambda checked=False, m=mode: self._set_crystal_display_mode(m))
        self.crystal_view_group.addAction(action)
        self.crystal_view_actions[mode] = action

    self.crystal_packing_display_action = QtGui.QAction("パッキング表示 ON/OFF...", self)
    self.crystal_packing_display_action.setCheckable(True)
    self.crystal_packing_display_action.triggered.connect(self.show_crystal_packing_display_dialog)

    self.crystal_packing_3x3x3_action = QtGui.QAction("Packingプリセット: 3x3x3", self)
    self.crystal_packing_3x3x3_action.triggered.connect(lambda: self.apply_crystal_packing_preset("packing_3x3x3"))

    self.crystal_shell_grow_action = QtGui.QAction("シェル展開...", self)
    self.crystal_shell_grow_action.triggered.connect(self.show_crystal_shell_grow_dialog)

    self.crystal_save_packing_state_action = QtGui.QAction("Packing状態を保存", self)
    self.crystal_save_packing_state_action.triggered.connect(self.save_current_crystal_packing_state)

    self.crystal_restore_packing_state_action = QtGui.QAction("Packing状態を復元", self)
    self.crystal_restore_packing_state_action.triggered.connect(self.restore_current_crystal_packing_state)

    self.crystal_view_along_a_action = QtGui.QAction("a軸方向から表示", self)
    self.crystal_view_along_a_action.triggered.connect(lambda: self.view_crystal_along_axis("a"))
    self.crystal_view_along_b_action = QtGui.QAction("b軸方向から表示", self)
    self.crystal_view_along_b_action.triggered.connect(lambda: self.view_crystal_along_axis("b"))
    self.crystal_view_along_c_action = QtGui.QAction("c軸方向から表示", self)
    self.crystal_view_along_c_action.triggered.connect(lambda: self.view_crystal_along_axis("c"))

    self.crystal_cell_frame_action = QtGui.QAction("単位胞枠", self)
    self.crystal_cell_frame_action.setCheckable(True)
    self.crystal_cell_frame_action.setChecked(True)
    self.crystal_cell_frame_action.toggled.connect(lambda checked: self._set_crystal_overlay_runtime_setting("crystal_overlay.cell_visible", checked))

    self.crystal_color_by_molecule_action = QtGui.QAction("分子単位で色分け", self)
    self.crystal_color_by_molecule_action.setCheckable(True)
    self.crystal_color_by_molecule_action.toggled.connect(self._set_crystal_color_by_molecule)

    self.crystal_hbond_action = QtGui.QAction("水素結合", self)
    self.crystal_hbond_action.setCheckable(True)
    self.crystal_hbond_action.toggled.connect(lambda checked: self._set_crystal_interaction_layer("hbond", checked))

    self.crystal_short_contact_action = QtGui.QAction("短接触", self)
    self.crystal_short_contact_action.setCheckable(True)
    self.crystal_short_contact_action.toggled.connect(lambda checked: self._set_crystal_interaction_layer("short_contact", checked))

    self.crystal_halogen_bond_action = QtGui.QAction("ハロゲン結合", self)
    self.crystal_halogen_bond_action.setCheckable(True)
    self.crystal_halogen_bond_action.toggled.connect(lambda checked: self._set_crystal_interaction_layer("halogen", checked))

    self.crystal_pi_action = QtGui.QAction("π–π相互作用", self)
    self.crystal_pi_action.setCheckable(True)
    self.crystal_pi_action.toggled.connect(lambda checked: self._set_crystal_interaction_layer("pi", checked))

    self.crystal_ch_pi_action = QtGui.QAction("C-H···π相互作用", self)
    self.crystal_ch_pi_action.setCheckable(True)
    self.crystal_ch_pi_action.toggled.connect(lambda checked: self._set_crystal_interaction_layer("ch_pi", checked))

    self.crystal_interaction_table_action = QtGui.QAction("相互作用一覧...", self)
    self.crystal_interaction_table_action.triggered.connect(self.show_crystal_interaction_table)

    self.crystal_interaction_explorer_action = QtGui.QAction("相互作用エクスプローラ...", self)
    self.crystal_interaction_explorer_action.triggered.connect(self.show_crystal_interaction_explorer)

    self.crystal_interaction_dock_action = QtGui.QAction("Dock型相互作用エクスプローラ", self)
    self.crystal_interaction_dock_action.triggered.connect(self.show_crystal_interaction_dock)

    self.crystal_interaction_network_action = QtGui.QAction("相互作用ネットワーク...", self)
    self.crystal_interaction_network_action.triggered.connect(self.show_crystal_interaction_network)

    self.crystal_custom_contact_action = QtGui.QAction("ユーザー定義contact...", self)
    self.crystal_custom_contact_action.triggered.connect(self.show_crystal_custom_contact_dialog)

    self.crystal_clear_custom_contact_action = QtGui.QAction("ユーザー定義contactを消去", self)
    self.crystal_clear_custom_contact_action.triggered.connect(self.clear_crystal_custom_contacts)

    self.crystal_contact_grow_action = QtGui.QAction("Contactからpackingを展開...", self)
    self.crystal_contact_grow_action.triggered.connect(self.show_crystal_contact_grow_dialog)

    self.crystal_graph_set_action = QtGui.QAction("Graph-set/ネットワーク要約...", self)
    self.crystal_graph_set_action.triggered.connect(self.show_crystal_graph_set_summary)

    self.crystal_motif_search_action = QtGui.QAction("モチーフ検索...", self)
    self.crystal_motif_search_action.triggered.connect(self.show_crystal_motif_search_report)

    self.crystal_ellipsoid_action = QtGui.QAction("熱楕円体/ADP", self)
    self.crystal_ellipsoid_action.setCheckable(True)
    self.crystal_ellipsoid_action.toggled.connect(lambda checked: self._set_crystal_overlay_runtime_setting("crystal_overlay.ellipsoid_visible", checked))

    self.crystal_ellipsoid_settings_action = QtGui.QAction("熱楕円体の表示設定...", self)
    self.crystal_ellipsoid_settings_action.triggered.connect(self.show_crystal_ellipsoid_settings_dialog)

    self.crystal_disorder_action = QtGui.QAction("Disorder/Occupancy 表示制御...", self)
    self.crystal_disorder_action.triggered.connect(self.show_crystal_disorder_filter_dialog)

    self.crystal_read_warnings_action = QtGui.QAction("CIF診断...", self)
    self.crystal_read_warnings_action.triggered.connect(self.show_crystal_read_warnings)

    self.crystal_metadata_action = QtGui.QAction("結晶メタデータ...", self)
    self.crystal_metadata_action.triggered.connect(self.show_crystal_metadata_dialog)

    self.crystal_periodic_measure_action = QtGui.QAction("周期境界測定...", self)
    self.crystal_periodic_measure_action.triggered.connect(self.show_crystal_periodic_measurement)

    self.crystal_slice_action = QtGui.QAction("スライス表示...", self)
    self.crystal_slice_action.triggered.connect(self.show_crystal_slice_dialog)

    self.crystal_miller_plane_action = QtGui.QAction("Miller面 ON/OFF", self)
    self.crystal_miller_plane_action.setCheckable(True)
    self.crystal_miller_plane_action.toggled.connect(self._set_crystal_miller_plane_visible)

    self.crystal_clear_miller_plane_action = QtGui.QAction("Miller面を消去", self)
    self.crystal_clear_miller_plane_action.triggered.connect(self.clear_crystal_miller_plane_overlay)

    self.crystal_void_action = QtGui.QAction("Void表面", self)
    self.crystal_void_action.setCheckable(True)
    self.crystal_void_action.toggled.connect(lambda checked: self._set_crystal_void_visible(checked))

    self.crystal_void_settings_action = QtGui.QAction("Void表面設定/推定...", self)
    self.crystal_void_settings_action.triggered.connect(self.show_crystal_void_options_dialog)

    self.crystal_polyhedra_action = QtGui.QAction("多面体", self)
    self.crystal_polyhedra_action.setCheckable(True)
    self.crystal_polyhedra_action.toggled.connect(lambda checked: self._set_crystal_overlay_runtime_setting("crystal_overlay.polyhedra_enabled", checked))

    self.crystal_xrd_action = QtGui.QAction("粉末XRDシミュレーション...", self)
    self.crystal_xrd_action.triggered.connect(self.show_crystal_powder_xrd)

    self.crystal_packing_compare_action = QtGui.QAction("Packing比較...", self)
    self.crystal_packing_compare_action.triggered.connect(self.show_crystal_packing_comparison)

    self.crystal_morphology_action = QtGui.QAction("BFDH形態", self)
    self.crystal_morphology_action.setCheckable(True)
    self.crystal_morphology_action.toggled.connect(lambda checked: self._set_crystal_overlay_runtime_setting("crystal_overlay.morphology_visible", checked))

    self.overlay_structures_action = QtGui.QAction("複数構造の重ね合わせ...", self)
    self.overlay_structures_action.triggered.connect(self.show_structure_overlay_dialog)

    self.multi_structure_scene_action = QtGui.QAction("複数構造を同時表示...", self)
    self.multi_structure_scene_action.triggered.connect(self.show_multi_structure_scene_dialog)

    self.manual_overlay_action = QtGui.QAction("対応原子を指定して重ね合わせ...", self)
    self.manual_overlay_action.triggered.connect(self.show_manual_overlay_dialog)

    self.overlay_manager_action = QtGui.QAction("重ね合わせマネージャ...", self)
    self.overlay_manager_action.triggered.connect(self.show_overlay_manager_dialog)

    self.overlay_report_action = QtGui.QAction("RMSD/差分レポート...", self)
    self.overlay_report_action.triggered.connect(self.show_overlay_report_dialog)

    self.overlay_difference_vectors_action = QtGui.QAction("差分ベクトル", self)
    self.overlay_difference_vectors_action.setCheckable(True)
    self.overlay_difference_vectors_action.toggled.connect(self.toggle_overlay_difference_vectors)

    self.extract_overlay_as_molecule_action = QtGui.QAction("表示中重ね合わせを通常分子として抽出", self)
    self.extract_overlay_as_molecule_action.triggered.connect(self.extract_overlay_as_molecule)

    self.crystal_complete_selected_molecule_action = QtGui.QAction("選択分子を全体表示", self)
    self.crystal_complete_selected_molecule_action.triggered.connect(self.show_selected_crystal_molecule_complete)

    self.crystal_selected_environment_action = QtGui.QAction("選択分子の周囲を表示...", self)
    self.crystal_selected_environment_action.triggered.connect(self.show_selected_crystal_environment)

    self.extract_selected_crystal_molecule_action = QtGui.QAction("選択分子を通常分子として抽出", self)
    self.extract_selected_crystal_molecule_action.triggered.connect(self.extract_selected_crystal_atoms)

    self.extract_displayed_crystal_action = QtGui.QAction("表示中packingを通常分子として抽出", self)
    self.extract_displayed_crystal_action.triggered.connect(self.extract_displayed_crystal_as_molecule)

    self.load_element_config_action = QtGui.QAction("環境設定...", self)
    self.load_element_config_action.setMenuRole(QtGui.QAction.MenuRole.PreferencesRole)
    self.load_element_config_action.triggered.connect(self.show_preferences)

    self.visual_preset_gaussview_action = QtGui.QAction("GaussView風", self)
    self.visual_preset_gaussview_action.triggered.connect(lambda: self.apply_visual_preset("gaussview"))

    self.visual_preset_chemcraft_action = QtGui.QAction("Chemcraft風", self)
    self.visual_preset_chemcraft_action.triggered.connect(lambda: self.apply_visual_preset("chemcraft"))

    self.visual_preset_mercury_action = QtGui.QAction("Mercury風", self)
    self.visual_preset_mercury_action.triggered.connect(lambda: self.apply_visual_preset("mercury"))

    self.visual_preset_publication_action = QtGui.QAction("論文図風", self)
    self.visual_preset_publication_action.triggered.connect(lambda: self.apply_visual_preset("publication"))

    self.show_shortcuts_action = QtGui.QAction("ショートカット一覧", self)
    self.show_shortcuts_action.triggered.connect(self.show_shortcuts_help)

    self.show_manual_action = QtGui.QAction("Molevia ヘルプ...", self)
    self.show_manual_action.setShortcut(QtGui.QKeySequence("F1"))
    self.show_manual_action.triggered.connect(self.show_context_help)

    self.help_quick_start_action = QtGui.QAction("クイックスタート", self)
    self.help_quick_start_action.triggered.connect(lambda: self.show_workflow_help_topic("quick_start"))
    self.help_shortcuts_reference_action = QtGui.QAction("キーボードショートカット", self)
    self.help_shortcuts_reference_action.triggered.connect(lambda: self.show_workflow_help_topic("keyboard_shortcuts"))
    self.help_molecule_editing_action = QtGui.QAction("分子の作成・編集", self)
    self.help_molecule_editing_action.triggered.connect(lambda: self.show_workflow_help_topic("molecule_editing"))
    self.help_calculation_setup_action = QtGui.QAction("計算入力の作成", self)
    self.help_calculation_setup_action.triggered.connect(lambda: self.show_workflow_help_topic("calculation_setup"))
    self.help_gaussian_results_action = QtGui.QAction("Gaussian計算結果", self)
    self.help_gaussian_results_action.triggered.connect(lambda: self.show_workflow_help_topic("gaussian_results"))
    self.help_workflow_help_action = QtGui.QAction("ワークフロー概要", self)
    self.help_workflow_help_action.triggered.connect(lambda: self.show_workflow_help_topic("workflow_help"))
    self.help_beta_limitations_action = QtGui.QAction("既知の制限", self)
    self.help_beta_limitations_action.triggered.connect(lambda: self.show_workflow_help_topic("beta_known_limitations"))
    self.help_troubleshooting_action = QtGui.QAction("トラブルシューティング", self)
    self.help_troubleshooting_action.triggered.connect(lambda: self.show_workflow_help_topic("troubleshooting"))
    self.help_remote_gaussian_action = QtGui.QAction("Remote Gaussian", self)
    self.help_remote_gaussian_action.triggered.connect(lambda: self.show_workflow_help_topic("remote_gaussian"))
    self.help_xtb_action = QtGui.QAction("xTB", self)
    self.help_xtb_action.triggered.connect(lambda: self.show_workflow_help_topic("xtb"))
    self.help_psi4_action = QtGui.QAction("PSI4", self)
    self.help_psi4_action.triggered.connect(lambda: self.show_workflow_help_topic("psi4"))
    self.help_lammps_action = QtGui.QAction("LAMMPS", self)
    self.help_lammps_action.triggered.connect(lambda: self.show_workflow_help_topic("lammps"))
    self.help_cube_esp_action = QtGui.QAction("Cube / ESP / 等値面", self)
    self.help_cube_esp_action.triggered.connect(lambda: self.show_workflow_help_topic("cube_esp_surface"))
    self.help_crystal_contacts_action = QtGui.QAction("結晶構造・分子間相互作用", self)
    self.help_crystal_contacts_action.triggered.connect(lambda: self.show_workflow_help_topic("crystal_contacts"))
    self.settings_diagnostics_action = QtGui.QAction("設定診断", self)
    self.settings_diagnostics_action.triggered.connect(self.show_settings_diagnostics)
    self.display_geometry_cache_status_action = QtGui.QAction("DisplayGeometry cache 状態", self)
    self.display_geometry_cache_status_action.triggered.connect(self.show_display_geometry_cache_status)
    self.native_status_action = QtGui.QAction("C++アクセラレーション状態", self)
    self.native_status_action.triggered.connect(self.show_native_acceleration_status)
    self.support_diagnostics_action = QtGui.QAction("診断情報...", self)
    self.support_diagnostics_action.triggered.connect(self.show_support_diagnostics)
    self.release_notes_action = QtGui.QAction("リリースノート", self)
    self.release_notes_action.triggered.connect(lambda: self.show_workflow_help_topic("release_notes"))
    self.license_info_action = QtGui.QAction("ライセンスとサードパーティ情報...", self)
    self.license_info_action.triggered.connect(lambda: self.show_workflow_help_topic("license_and_third_party"))

    self.about_action = QtGui.QAction("Moleviaについて...", self)
    self.about_action.setMenuRole(QtGui.QAction.MenuRole.AboutRole)
    self.about_action.triggered.connect(self.show_about)
