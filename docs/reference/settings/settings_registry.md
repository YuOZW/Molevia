# Molevia scoped settings registry

This document is the current registry-facing reference for Molevia scoped settings. The table is intentionally exhaustive: every key registered in `DEFAULT_SETTINGS_REGISTRY` appears exactly once.

Scope behavior uses the section-level model described in `scoped_settings_design.md`: persistent defaults initialize runtime, runtime drives tool-view edits when `個別設定を有効` is off, and structure overrides drive edits when it is on.

## Section: `visual`

- Label: 表示設定
- Structure override: supported
- Enabled predicate: always enabled

| Key | Section | Label | Default | Type | Persistent storage | Dirty categories | Allowed values |
|---|---|---|---|---|---|---|---|
| `visual.display_mode` | `visual` | 表示形式 | `'Ball-and-stick'` | `str` | `default_display_mode` | `geometry, material` | 'Ball-and-stick', 'CPK', 'VDW', 'Line' |
| `visual.color_mode` | `visual` | カラー | `'Default'` | `str` | `default_color_mode` | `material` | 'Default', 'Monochrome' |
| `visual.style_mode` | `visual` | スタイル | `'Default'` | `str` | `default_style_mode` | `material` | 'Default', 'Pastel', 'Flat', 'Plastic', 'Metallic', 'Glass', 'Matte' |
| `visual.bond_order_display_mode` | `visual` | 結合次数表示 | `'Explicit'` | `str` | `default_bond_order_display_mode` | `geometry, material` | 'Explicit', 'Single' |
| `visual.auto_bond_order_inference` | `visual` | 結合次数の自動判定 | `'conservative'` | `str` | `auto_bond_order_inference` | `geometry` | 'off', 'conservative' |
| `visual.atom_label_mode` | `visual` | 原子ラベル | `'none'` | `str` | `registry default` | `label` | 'none', 'element', 'index', 'atomic_number', 'charge', 'property' |
| `visual.outline_emphasis_enabled` | `visual` | 輪郭強調 | `False` | `bool` | `default_outline_emphasis_enabled` | `material` | - |

## Section: `crystal`

- Label: 結晶表示
- Structure override: supported
- Enabled predicate: custom

| Key | Section | Label | Default | Type | Persistent storage | Dirty categories | Allowed values |
|---|---|---|---|---|---|---|---|
| `crystal.display_mode` | `crystal` | 結晶表示モード | `'asymmetric'` | `str` | `crystal_default_packing_mode` | `camera_plan, crystal_geometry` | 'asymmetric', 'complete_asymmetric_molecules', 'asu_symmetry', 'unit_cell', 'packing_1x1x1', 'packing_2x2x2', 'packing_3x3x3', 'asu_symmetry_packing_1x1x1', 'asu_symmetry_packing_2x2x2', 'asu_symmetry_packing_3x3x3', 'packing_custom', 'asu_symmetry_packing_custom' |
| `crystal.packing_range` | `crystal` | パッキング範囲 | `None` | `tuple | list | NoneType` | `registry default` | `camera_plan, crystal_geometry` | - |
| `crystal.raw_asu_symmetry_expansion` | `crystal` | ASU対称展開 | `False` | `bool` | `registry default` | `camera_plan, crystal_geometry` | - |
| `crystal.molecule_preserving_packing` | `crystal` | 分子保持パッキング | `True` | `bool` | `registry default` | `camera_plan, crystal_geometry` | - |
| `crystal.major_occupancy_only` | `crystal` | major occupancy のみ | `False` | `bool` | `registry default` | `camera_plan, crystal_geometry` | - |
| `crystal.min_occupancy_filter` | `crystal` | 最小 occupancy | `None` | `float | int | NoneType` | `registry default` | `camera_plan, crystal_geometry` | - |
| `crystal.disorder_group_filters` | `crystal` | disorder group | `[]` | `list | tuple | str` | `registry default` | `camera_plan, crystal_geometry` | - |
| `crystal.disorder_assembly_choices` | `crystal` | assemblyごとの表示group | `{}` | `dict` | `registry default` | `camera_plan, crystal_geometry` | assemblyごとのgroup指定 |
| `crystal.disorder_assembly_filters` | `crystal` | disorder assembly | `[]` | `list | tuple | str` | `registry default` | `camera_plan, crystal_geometry` | - |
| `crystal.disorder_include_ungrouped` | `crystal` | group未設定を表示 | `False` | `bool` | `registry default` | `camera_plan, crystal_geometry` | - |
| `crystal.disorder_include_unassembled` | `crystal` | assembly未設定を表示 | `False` | `bool` | `registry default` | `camera_plan, crystal_geometry` | - |
| `crystal.show_hidden_disorder_parts` | `crystal` | 非表示disorder partを記録 | `False` | `bool` | `registry default` | `camera_plan, crystal_geometry` | - |
| `crystal.selected_disorder_component` | `crystal` | 選択disorder component | `''` | `str` | `registry default` | `camera_plan, crystal_geometry` | - |

## Section: `crystal_overlay`

- Label: 結晶オーバーレイ
- Structure override: supported
- Enabled predicate: custom

| Key | Section | Label | Default | Type | Persistent storage | Dirty categories | Allowed values |
|---|---|---|---|---|---|---|---|
| `crystal_overlay.cell_visible` | `crystal_overlay` | 単位胞枠 | `True` | `bool` | `registry default` | `overlay` | - |
| `crystal_overlay.hbond_visible` | `crystal_overlay` | 水素結合 | `False` | `bool` | `registry default` | `overlay` | - |
| `crystal_overlay.short_contact_visible` | `crystal_overlay` | 短接触 | `False` | `bool` | `registry default` | `overlay` | - |
| `crystal_overlay.halogen_visible` | `crystal_overlay` | ハロゲン結合 | `False` | `bool` | `registry default` | `overlay` | - |
| `crystal_overlay.pi_visible` | `crystal_overlay` | π–π | `False` | `bool` | `registry default` | `overlay` | - |
| `crystal_overlay.ch_pi_visible` | `crystal_overlay` | C-H···π | `False` | `bool` | `registry default` | `overlay` | - |
| `crystal_overlay.custom_contact_visible` | `crystal_overlay` | ユーザー定義contact | `False` | `bool` | `registry default` | `overlay` | - |
| `crystal_overlay.highlight_contact_visible` | `crystal_overlay` | ハイライトcontact | `False` | `bool` | `registry default` | `overlay` | - |
| `crystal_overlay.ellipsoid_visible` | `crystal_overlay` | 熱楕円体/ADP | `False` | `bool` | `registry default` | `overlay` | - |
| `crystal_overlay.ellipsoid_probability` | `crystal_overlay` | 熱楕円体確率 | `50` | `int` | `registry default` | `overlay` | 10, 30, 50, 70, 90, 95, 99 |
| `crystal_overlay.ellipsoid_style` | `crystal_overlay` | 熱楕円体スタイル | `'solid'` | `str` | `registry default` | `overlay` | 'solid', 'wireframe', 'translucent', 'ortep' |
| `crystal_overlay.miller_plane_visible` | `crystal_overlay` | Miller面 | `False` | `bool` | `registry default` | `overlay` | - |
| `crystal_overlay.void_visible` | `crystal_overlay` | Void表面 | `False` | `bool` | `registry default` | `overlay` | - |
| `crystal_overlay.polyhedra_enabled` | `crystal_overlay` | Polyhedra | `False` | `bool` | `registry default` | `overlay` | - |
| `crystal_overlay.morphology_visible` | `crystal_overlay` | BFDH形態 | `False` | `bool` | `registry default` | `overlay` | - |

## Section: `analysis`

- Label: 解析条件
- Structure override: supported
- Enabled predicate: custom

| Key | Section | Label | Default | Type | Persistent storage | Dirty categories | Allowed values |
|---|---|---|---|---|---|---|---|
| `analysis.xrd_wavelength` | `analysis` | XRD wavelength | `1.5406` | `float` | `registry default` | `analysis_xrd` | - |
| `analysis.xrd_wavelength_preset` | `analysis` | XRD wavelength preset | `'Cu Kα'` | `str` | `registry default` | `analysis_xrd` | - |
| `analysis.xrd_two_theta_max` | `analysis` | XRD 2θ max | `60.0` | `float` | `registry default` | `analysis_xrd` | - |
| `analysis.xrd_fwhm` | `analysis` | XRD FWHM | `0.15` | `float` | `registry default` | `analysis_xrd` | - |
| `analysis.xrd_peak_label_min_intensity` | `analysis` | XRD peak label minimum intensity | `5.0` | `float` | `registry default` | `analysis_xrd` | - |
| `analysis.xrd_reference_tolerance` | `analysis` | XRD reference match tolerance | `0.15` | `float` | `registry default` | `analysis_xrd` | - |
| `analysis.xrd_reference_pattern` | `analysis` | XRD reference pattern | `''` | `str` | `registry default` | `analysis_xrd` | - |
| `analysis.void_probe_radius` | `analysis` | Void probe radius | `1.2` | `float` | `registry default` | `analysis_void` | - |
| `analysis.void_grid` | `analysis` | Void grid | `28` | `int` | `registry default` | `analysis_void` | - |
| `analysis.void_threshold` | `analysis` | Void threshold | `0.0` | `float` | `registry default` | `analysis_void` | - |
| `analysis.void_surface_style` | `analysis` | Void surface style | `'surface'` | `str` | `registry default` | `analysis_void` | - |
| `analysis.miller_hkl` | `analysis` | Miller plane hkl | `'1 0 0'` | `str` | `registry default` | `analysis_miller` | - |
| `analysis.polyhedra_center_elements` | `analysis` | Polyhedra center elements | `'*'` | `str` | `registry default` | `analysis_polyhedra` | - |
| `analysis.polyhedra_ligand_elements` | `analysis` | Polyhedra ligand elements | `'*'` | `str` | `registry default` | `analysis_polyhedra` | - |
| `analysis.polyhedra_min_distance` | `analysis` | Polyhedra min distance | `1.4` | `float` | `registry default` | `analysis_polyhedra` | - |
| `analysis.polyhedra_max_distance` | `analysis` | Polyhedra max distance | `3.1` | `float` | `registry default` | `analysis_polyhedra` | - |
| `analysis.morphology_max_index` | `analysis` | BFDH morphology max hkl index | `3` | `int` | `registry default` | `analysis_morphology` | - |
| `analysis.custom_contact_element1` | `analysis` | Custom contact element 1 | `'*'` | `str` | `registry default` | `analysis_custom_contact` | - |
| `analysis.custom_contact_element2` | `analysis` | Custom contact element 2 | `'*'` | `str` | `registry default` | `analysis_custom_contact` | - |
| `analysis.custom_contact_min` | `analysis` | Custom contact min | `0.0` | `float` | `registry default` | `analysis_custom_contact` | - |
| `analysis.custom_contact_max` | `analysis` | Custom contact max | `4.0` | `float` | `registry default` | `analysis_custom_contact` | - |
| `analysis.custom_contact_include_intra` | `analysis` | Custom contact include intra | `False` | `bool` | `registry default` | `analysis_custom_contact` | - |
| `analysis.custom_contact_exclude_bonded` | `analysis` | Custom contact exclude bonded | `True` | `bool` | `registry default` | `analysis_custom_contact` | - |
| `analysis.interaction_grow_radius` | `analysis` | Contact grow radius | `8.0` | `float` | `registry default` | `analysis_interaction_grow` | - |
| `analysis.interaction_grow_generations` | `analysis` | Contact grow generations | `1` | `int` | `registry default` | `analysis_interaction_grow` | - |

## Section: `camera`

- Label: カメラ
- Structure override: supported
- Enabled predicate: always enabled

| Key | Section | Label | Default | Type | Persistent storage | Dirty categories | Allowed values |
|---|---|---|---|---|---|---|---|
| `camera.projection_mode` | `camera` | カメラ投影 | `'Perspective'` | `str` | `default_camera_projection_mode` | `camera_plan` | 'Perspective', 'Orthographic' |
| `camera.view_policy` | `camera` | 視点方針 | `'per_file'` | `str` | `view_camera_policy` | `camera_plan` | 'per_file', 'shared_zoom', 'reset' |
