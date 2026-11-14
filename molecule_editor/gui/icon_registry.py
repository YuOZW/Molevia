from __future__ import annotations

"""Central icon registry for Molevia GUI actions and buttons.

The registry keeps icon identifiers, asset paths, and common application helpers
in one place so future UI work does not scatter hard-coded ``setIcon`` calls
throughout dialogs.  Missing icons intentionally fall back to a null ``QIcon``;
icons should never prevent application startup.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from PySide6 import QtCore, QtGui, QtWidgets



@dataclass(frozen=True)
class IconSpec:
    icon_id: str
    category: str
    filename: str
    description: str = ""


_ASSET_ROOT = Path(__file__).resolve().parents[1] / "assets" / "icons"
_COMMON_DIR = "common"

_ICON_PATH_CACHE: dict[str, Path | None] = {}
_ICON_CACHE: dict[str, QtGui.QIcon] = {}


def _spec(icon_id: str, category: str, description: str = "") -> IconSpec:
    return IconSpec(icon_id=icon_id, category=category, filename=f"{icon_id}.svg", description=description)


ICON_SPECS: dict[str, IconSpec] = {
    spec.icon_id: spec
    for spec in [
        _spec("file_new", "actions", "新規ファイル"),
        _spec("file_open", "actions", "ファイルを開く"),
        _spec("file_save", "actions", "保存"),
        _spec("file_save_as", "actions", "名前を付けて保存"),
        _spec("image_save", "actions", "画像として保存"),
        _spec("image_copy", "actions", "画像をコピー"),
        _spec("transparent_copy", "actions", "透明背景画像をコピー"),
        _spec("report_export", "actions", "レポート書き出し"),
        _spec("table_export", "actions", "CSV/表を書き出し"),
        _spec("frames_export", "actions", "フレーム書き出し"),
        _spec("exit", "actions", "終了"),
        _spec("undo", "edit", "元に戻す"),
        _spec("redo", "edit", "やり直し"),
        _spec("selection_clear", "edit", "選択解除"),
        _spec("selection_all", "edit", "全選択"),
        _spec("selection_invert", "edit", "選択反転"),
        _spec("delete", "edit", "削除"),
        _spec("bond_edit", "edit", "結合編集"),
        _spec("distance", "edit", "距離/結合長"),
        _spec("angle", "edit", "角度"),
        _spec("dihedral", "edit", "二面角"),
        _spec("translate", "edit", "並進"),
        _spec("rotate", "edit", "回転"),
        _spec("build_mode", "build", "構築モード"),
        _spec("edit_mode", "build", "編集モード"),
        _spec("structure_builder", "build", "構造ビルダー"),
        _spec("add_hydrogen", "build", "水素追加"),
        _spec("hydrogen_layout", "build", "水素再配置"),
        _spec("atom_delete", "build", "原子削除"),
        _spec("valence_up", "build", "価数アップ"),
        _spec("valence_down", "build", "価数ダウン"),
        _spec("quick_clean", "build", "クイッククリーニング"),
        _spec("generate_3d", "build", "3D構造生成"),
        _spec("conformer", "build", "コンフォマー生成"),
        _spec("center_view", "view", "中心に移動"),
        _spec("axes", "view", "軸の表示"),
        _spec("outline", "view", "輪郭強調"),
        _spec("palette", "view", "カラー"),
        _spec("style", "view", "スタイル"),
        _spec("preset", "view", "表示プリセット"),
        _spec("orbital", "volume", "分子軌道"),
        _spec("surface_map", "volume", "表面解析"),
        _spec("volume_grid", "volume", "Volume/Grid"),
        _spec("cube_math", "volume", "Cube演算"),
        _spec("slice", "volume", "Slice/Contour"),
        _spec("calculation_setup", "calculation", "計算セットアップ"),
        _spec("remote_profile", "calculation", "Remote profile"),
        _spec("remote_submit", "calculation", "リモート投入"),
        _spec("job_dashboard", "calculation", "Job Dashboard"),
        _spec("result_dashboard", "calculation", "Result Dashboard"),
        _spec("trajectory", "calculation", "Trajectory"),
        _spec("unit_cell", "crystal", "単位胞"),
        _spec("molecule_color", "crystal", "分子色分け"),
        _spec("hbond", "crystal", "水素結合"),
        _spec("short_contact", "crystal", "短接触"),
        _spec("halogen_bond", "crystal", "ハロゲン結合"),
        _spec("pi_stack", "crystal", "π–π相互作用"),
        _spec("contact_table", "crystal", "相互作用一覧"),
        _spec("contact_grow", "crystal", "接触に基づく展開"),
        _spec("motif", "crystal", "Motif search"),
        _spec("ellipsoid", "crystal", "熱楕円体/ADP"),
        _spec("disorder", "crystal", "Disorder/Occupancy"),
        _spec("xrd", "crystal", "粉末XRD"),
        _spec("void", "crystal", "Void解析"),
        _spec("miller_plane", "crystal", "Miller面"),
        _spec("polyhedra", "crystal", "Polyhedra"),
        _spec("morphology", "crystal", "BFDH morphology"),
        _spec("overlay", "overlay", "重ね合わせ"),
        _spec("overlay_manager", "overlay", "重ね合わせ管理"),
        _spec("difference_vectors", "overlay", "差分ベクトル"),
        _spec("help", "status", "Help"),
        _spec("settings", "status", "設定"),
        _spec("warning", "status", "警告"),
        _spec("error", "status", "エラー"),
        _spec("readonly", "status", "読み取り専用"),
        _spec("running", "status", "実行中"),
    ]
}


MAIN_WINDOW_ACTION_ICON_MAP: Mapping[str, str] = {
    "new_action": "file_new",
    "open_action": "file_open",
    "save_action": "file_save",
    "save_as_action": "file_save_as",
    "save_image_action": "image_save",
    "copy_image_action": "image_copy",
    "copy_transparent_image_action": "transparent_copy",
    "export_report_action": "report_export",
    "export_atoms_csv_action": "table_export",
    "export_bonds_csv_action": "table_export",
    "export_measurements_csv_action": "table_export",
    "export_crystal_interactions_csv_action": "table_export",
    "export_overlay_rmsd_csv_action": "table_export",
    "export_rotation_frames_action": "frames_export",
    "clear_open_files_action": "delete",
    "quit_action": "exit",
    "undo_action": "undo",
    "redo_action": "redo",
    "clear_selection_action": "selection_clear",
    "select_all_action": "selection_all",
    "invert_selection_action": "selection_invert",
    "delete_atoms_action": "delete",
    "change_bond_action": "bond_edit",
    "infer_bond_orders_action": "bond_edit",
    "change_distance_action": "distance",
    "change_angle_action": "angle",
    "change_dihedral_action": "dihedral",
    "select_component_action": "selection_all",
    "translate_selected_action": "translate",
    "rotate_selected_action": "rotate",
    "rotate_bond_axis_action": "rotate",
    "axes_action": "axes",
    "center_view_action": "center_view",
    "outline_emphasis_action": "outline",
    "mo_analysis_action": "orbital",
    "surface_map_action": "surface_map",
    "volume_manager_action": "volume_grid",
    "cube_math_action": "cube_math",
    "volume_slice_action": "slice",
    "calculation_setup_action": "calculation_setup",
    "job_dashboard_action": "job_dashboard",
    "result_dashboard_action": "result_dashboard",
    "trajectory_viewer_action": "trajectory",
    "structure_builder_action": "structure_builder",
    "edit_mode_action": "edit_mode",
    "build_mode_action": "build_mode",
    "builder_delete_atom_action": "atom_delete",
    "builder_valence_up_action": "valence_up",
    "builder_valence_down_action": "valence_down",
    "quick_clean_action": "quick_clean",
    "quick_clean_settings_action": "settings",
    "add_missing_hydrogens_action": "add_hydrogen",
    "relayout_hydrogens_action": "hydrogen_layout",
    "generate_3d_action": "generate_3d",
    "conformer_search_action": "conformer",
    "visual_preset_gaussview_action": "preset",
    "visual_preset_chemcraft_action": "preset",
    "visual_preset_mercury_action": "preset",
    "visual_preset_publication_action": "preset",
    "crystal_cell_frame_action": "unit_cell",
    "crystal_color_by_molecule_action": "molecule_color",
    "crystal_hbond_action": "hbond",
    "crystal_short_contact_action": "short_contact",
    "crystal_halogen_bond_action": "halogen_bond",
    "crystal_pi_action": "pi_stack",
    "crystal_ch_pi_action": "pi_stack",
    "crystal_interaction_table_action": "contact_table",
    "crystal_interaction_explorer_action": "contact_table",
    "crystal_interaction_dock_action": "contact_table",
    "crystal_interaction_network_action": "motif",
    "crystal_custom_contact_action": "bond_edit",
    "crystal_clear_custom_contact_action": "delete",
    "crystal_contact_grow_action": "contact_grow",
    "crystal_graph_set_action": "motif",
    "crystal_motif_search_action": "motif",
    "crystal_ellipsoid_action": "ellipsoid",
    "crystal_ellipsoid_settings_action": "settings",
    "crystal_disorder_action": "disorder",
    "crystal_read_warnings_action": "warning",
    "crystal_metadata_action": "unit_cell",
    "crystal_periodic_measure_action": "distance",
    "crystal_slice_action": "slice",
    "crystal_miller_plane_action": "miller_plane",
    "crystal_clear_miller_plane_action": "delete",
    "crystal_void_action": "void",
    "crystal_void_settings_action": "settings",
    "crystal_polyhedra_action": "polyhedra",
    "crystal_xrd_action": "xrd",
    "crystal_packing_compare_action": "overlay",
    "crystal_morphology_action": "morphology",
    "extract_selected_crystal_molecule_action": "selection_all",
    "extract_displayed_crystal_action": "unit_cell",
    "crystal_complete_selected_molecule_action": "unit_cell",
    "crystal_selected_environment_action": "contact_grow",
    "overlay_structures_action": "overlay",
    "manual_overlay_action": "overlay",
    "multi_structure_scene_action": "overlay",
    "overlay_manager_action": "overlay_manager",
    "overlay_report_action": "report_export",
    "overlay_difference_vectors_action": "difference_vectors",
    "extract_overlay_as_molecule_action": "selection_all",
    "show_manual_action": "help",
    "show_shortcuts_action": "help",
    "help_quick_start_action": "help",
    "help_workflow_help_action": "help",
    "help_shortcuts_reference_action": "help",
    "help_beta_limitations_action": "help",
    "help_beta_checklist_action": "help",
    "help_remote_gaussian_action": "remote_submit",
    "help_cube_esp_action": "surface_map",
    "help_crystal_contacts_action": "hbond",
    "load_element_config_action": "settings",
    "settings_diagnostics_action": "settings",
    "display_geometry_cache_status_action": "settings",
    "native_status_action": "settings",
    "about_action": "help",
}

# Icon-only actions must remain safe to understand with tooltip/status/accessible
# text.  Destructive and run/submit/stop actions are deliberately excluded.
ICON_ONLY_MAIN_TOOLBAR_ACTIONS = {
    "open_action",
    "save_image_action",
    "copy_image_action",
    "edit_mode_action",
    "build_mode_action",
    "builder_delete_atom_action",
    "builder_valence_up_action",
    "builder_valence_down_action",
    "quick_clean_action",
}

DANGEROUS_OR_EXECUTION_ACTIONS = {
    "delete_atoms_action",
    "clear_open_files_action",
    "crystal_clear_custom_contact_action",
    "crystal_clear_miller_plane_action",
}


def icon_assets_root() -> Path:
    return _ASSET_ROOT


def registered_icon_specs() -> tuple[IconSpec, ...]:
    return tuple(ICON_SPECS.values())


def clear_icon_cache() -> None:
    """Clear process-local icon path and QIcon caches."""

    _ICON_PATH_CACHE.clear()
    _ICON_CACHE.clear()


def icon_path(icon_id: str, *, dark: bool | None = None) -> Path | None:
    """Return the single light-theme icon asset.

    ``dark`` remains accepted for source compatibility with extensions written
    before dark-mode support was removed, but it no longer affects resolution.
    """

    key = str(icon_id)
    if key in _ICON_PATH_CACHE:
        return _ICON_PATH_CACHE[key]
    spec = ICON_SPECS.get(icon_id)
    if spec is None:
        _ICON_PATH_CACHE[key] = None
        return None
    candidates = [
        _ASSET_ROOT / "light" / spec.category / spec.filename,
        _ASSET_ROOT / _COMMON_DIR / spec.category / spec.filename,
    ]
    resolved = next((path for path in candidates if path.exists()), None)
    _ICON_PATH_CACHE[key] = resolved
    return resolved


def missing_icon_ids(*, dark: bool | None = None) -> list[str]:
    return [spec.icon_id for spec in registered_icon_specs() if icon_path(spec.icon_id) is None]


def load_icon(icon_id: str, *, app: QtWidgets.QApplication | None = None) -> QtGui.QIcon:
    key = str(icon_id)
    cached = _ICON_CACHE.get(key)
    if cached is not None:
        return cached
    path = icon_path(icon_id)
    icon = QtGui.QIcon() if path is None else QtGui.QIcon(str(path))
    _ICON_CACHE[key] = icon
    return icon


def _clean_action_text(text: str) -> str:
    return text.replace("&", "").split("\t", 1)[0].strip()


def _ensure_action_accessibility(action: QtGui.QAction) -> None:
    text = _clean_action_text(action.text())
    if text and not action.toolTip():
        action.setToolTip(text)
    if text and not action.statusTip():
        action.setStatusTip(action.toolTip() or text)
    if text and not action.property("molevia_accessible_name"):
        action.setProperty("molevia_accessible_name", text)


def apply_icon_to_action(action: QtGui.QAction, icon_id: str) -> bool:
    """Apply an icon and safe accessibility metadata to a QAction.

    Returns True when a concrete icon was found.  A missing icon leaves the
    action usable and simply returns False.
    """

    icon = load_icon(icon_id)
    found = not icon.isNull()
    if found:
        action.setIcon(icon)
        try:
            action.setIconVisibleInMenu(True)
        except Exception:
            pass
    _ensure_action_accessibility(action)
    action.setProperty("molevia_icon_id", icon_id)
    return found


def apply_icon_to_button(button: QtWidgets.QAbstractButton, icon_id: str) -> bool:
    icon = load_icon(icon_id)
    found = not icon.isNull()
    if found:
        button.setIcon(icon)
    text = _clean_action_text(button.text())
    label = button.toolTip() or text
    if label and not button.toolTip():
        button.setToolTip(label)
    if label and not button.statusTip():
        button.setStatusTip(label)
    if label and not button.accessibleName():
        button.setAccessibleName(label)
    button.setProperty("molevia_icon_id", icon_id)
    return found


def prepare_main_window_action_icon_metadata(window: QtWidgets.QMainWindow) -> None:
    """Attach icon identifiers/accessibility metadata without loading SVG assets."""

    for attr, icon_id in MAIN_WINDOW_ACTION_ICON_MAP.items():
        action = getattr(window, attr, None)
        if isinstance(action, QtGui.QAction):
            _ensure_action_accessibility(action)
            action.setProperty("molevia_icon_id", icon_id)


def _apply_action_attrs(window: QtWidgets.QMainWindow, attrs: Iterable[str]) -> dict[str, bool]:
    results: dict[str, bool] = {}
    for attr in attrs:
        icon_id = MAIN_WINDOW_ACTION_ICON_MAP.get(str(attr))
        action = getattr(window, str(attr), None)
        if icon_id and isinstance(action, QtGui.QAction):
            results[str(attr)] = apply_icon_to_action(action, icon_id)
    existing = dict(getattr(window, "_molevia_icon_results", {}) or {})
    existing.update(results)
    setattr(window, "_molevia_icon_results", existing)
    return results


def apply_toolbar_icons_to_main_window_actions(window: QtWidgets.QMainWindow) -> dict[str, bool]:
    return _apply_action_attrs(window, sorted(ICON_ONLY_MAIN_TOOLBAR_ACTIONS))


def apply_icons_to_main_window_actions(
    window: QtWidgets.QMainWindow,
    action_attrs: Sequence[str] | None = None,
) -> dict[str, bool]:
    """Apply all or selected registered MainWindow action icons."""

    prepare_main_window_action_icon_metadata(window)
    attrs = tuple(MAIN_WINDOW_ACTION_ICON_MAP) if action_attrs is None else tuple(action_attrs)
    return _apply_action_attrs(window, attrs)


def _menu_action_attrs(window: QtWidgets.QMainWindow, menu: QtWidgets.QMenu) -> tuple[str, ...]:
    menu_actions = set(menu.actions())
    return tuple(
        attr
        for attr in MAIN_WINDOW_ACTION_ICON_MAP
        if isinstance(getattr(window, attr, None), QtGui.QAction)
        and getattr(window, attr) in menu_actions
    )


def install_deferred_main_window_menu_icons(window: QtWidgets.QMainWindow) -> None:
    """Load menu-only icons only when their containing menu is first opened."""

    applied: set[int] = set()
    setattr(window, "_molevia_menu_icon_applied", applied)
    for menu in window.menuBar().findChildren(QtWidgets.QMenu):
        def apply_menu_icons(menu: QtWidgets.QMenu = menu) -> None:
            key = id(menu)
            if key in applied:
                return
            _apply_action_attrs(window, _menu_action_attrs(window, menu))
            applied.add(key)
        menu.aboutToShow.connect(apply_menu_icons)


def refresh_main_window_icons(window: QtWidgets.QMainWindow) -> None:
    """Invalidate icon caches while keeping menus deferred."""

    clear_icon_cache()
    for attr in MAIN_WINDOW_ACTION_ICON_MAP:
        action = getattr(window, attr, None)
        if isinstance(action, QtGui.QAction) and attr not in ICON_ONLY_MAIN_TOOLBAR_ACTIONS:
            action.setIcon(QtGui.QIcon())
    applied = getattr(window, "_molevia_menu_icon_applied", None)
    if isinstance(applied, set):
        applied.clear()
    apply_toolbar_icons_to_main_window_actions(window)


def apply_icon_only_toolbar_policy(toolbar: QtWidgets.QToolBar, action_attrs: Iterable[str]) -> None:
    """Configure a toolbar for compact icon-only use without touching menus."""

    toolbar.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonIconOnly)
    toolbar.setIconSize(QtCore.QSize(24, 24))
    names = set(action_attrs)
    toolbar.setProperty("molevia_icon_only_action_attrs", sorted(names))
    for action in toolbar.actions():
        _ensure_action_accessibility(action)
