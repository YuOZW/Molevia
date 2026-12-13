from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.version import APP_DISPLAY_NAME
from molecule_editor.core.performance import perf_event, perf_span
from molecule_editor.core.startup_trace import startup_duration, startup_mark, startup_span, startup_timer

# Source-compatibility marker for native status report tooling:
# native_status_action is created in main_window_actions.py with the label
# "C++アクセラレーション状態" and installed into the Help menu.
from molecule_editor.config.constants import (
    ATOM_LABEL_MODE_LABELS,
    BOND_ORDER_DISPLAY_MODE_LABELS,
    BOND_ORDER_DISPLAY_MODES,
    CAMERA_PROJECTION_LABELS,
    CAMERA_PROJECTION_MODES,
    CRYSTAL_VIEW_LABELS,
    COLOR_MODE_LABELS,
    COLOR_MODES,
    DISPLAY_MODE_LABELS,
    EXPORT_IMAGE_SCALE_DEFAULT,
    EXPORT_IMAGE_SCALE_MAX,
    DISPLAY_MODES,
    MO_MODES,
    SAVE_STRUCTURE_FILTER,
    STYLE_MODE_LABELS,
    STYLE_MODES,
    VIEW_CAMERA_POLICY_LABELS,
    VIEW_CAMERA_POLICY_MODES,
    SUPPORTED_STRUCTURE_FILTER,
)
from molecule_editor.gui.lazy_numeric_helpers import (
    angle_deg,
    component_containing_selection,
    dihedral_deg,
    distance,
    rotate_atom_indices,
    rotate_bond_axis_side,
    set_angle_ex,
    set_dihedral_ex,
    set_distance_ex,
    translate_atom_indices,
    valid_atom_indices,
)
from molecule_editor.core.models import Atom, Bond, Molecule, bond_effective_valence_order, normalize_bond_order
from molecule_editor.core.edit_history import (
    GeometryEditHistory,
    current_differs_from_snapshot,
    make_snapshot,
    restore_snapshot_data,
)
from molecule_editor.core.documents import (
    DocumentCapabilities,
    DocumentEditError,
    DocumentKind,
    annotate_document_kind,
    capabilities_for_molecule,
    document_kind_for_molecule,
    document_label,
    is_crystal_document,
    require_geometry_editable,
)
from molecule_editor.core.document_io import documents_to_molecules, read_structure_documents
from molecule_editor.core.coordinate_text import COORDINATE_TEXT_FORMATS
from molecule_editor.core.molecule_io import (
    molecule_summary_text,
    molecule_to_xyz_text,
    save_structure_file,
    update_molecule_from_xyz_text,
)
from molecule_editor.gui.action_registry import install_registered_main_window_actions
from molecule_editor.gui.app_icon import apply_app_icon
from molecule_editor.gui.help_controller import HelpController
from molecule_editor.gui.main_window_actions import create_main_window_actions
from molecule_editor.gui.main_window_menus import create_main_window_menus
from molecule_editor.gui.main_window_status import MainWindowStatusMixin
from molecule_editor.gui.main_window_startup import MainWindowStartupMixin
from molecule_editor.gui.icon_registry import (
    ICON_ONLY_MAIN_TOOLBAR_ACTIONS,
    apply_icon_only_toolbar_policy,
    apply_toolbar_icons_to_main_window_actions,
    install_deferred_main_window_menu_icons,
    prepare_main_window_action_icon_metadata,
)
from molecule_editor.gui.numeric_controls import NumericSpinSlider, StableComboBox, disable_wheel
from molecule_editor.gui.lazy_molecule_view import LazyMoleculeViewHost
from molecule_editor.gui.vtk_prewarm import VtkPrewarmController
from molecule_editor.gui.main_window_crystal_actions import CrystalActionsMixin
from molecule_editor.gui.main_window_overlay_actions import OverlayActionsMixin
from molecule_editor.gui.main_window_export_actions import ExportActionsMixin
from molecule_editor.gui.workspace_manager import WorkspaceManagerMixin
from molecule_editor.gui.main_window_workflow import MainWindowWorkflowMixin
from molecule_editor.gui.main_window_calculation_browser import CalculationBrowserMixin
from molecule_editor.gui.main_window_input_events import MainWindowInputEventsMixin
from molecule_editor.gui.main_window_file_actions import MainWindowFileActionsMixin
from molecule_editor.gui.main_window_camera_policy import MainWindowCameraPolicyMixin
from molecule_editor.gui.main_window_view_state import MainWindowViewStateMixin
from molecule_editor.gui.main_window_tree_selection import MainWindowTreeSelectionMixin
from molecule_editor.gui.main_window_visual_settings import MainWindowVisualSettingsMixin
from molecule_editor.gui.main_window_crystal_settings import MainWindowCrystalSettingsMixin
from molecule_editor.gui.main_window_crystal_overlay_settings import MainWindowCrystalOverlaySettingsMixin
from molecule_editor.gui.main_window_analysis_settings import MainWindowAnalysisSettingsMixin
from molecule_editor.gui.main_window_settings_scope_bulk import MainWindowSettingsScopeBulkMixin
from molecule_editor.gui.main_window_diagnostics import MainWindowDiagnosticsMixin
from molecule_editor.gui.main_window_mo_analysis import MainWindowMoAnalysisMixin
from molecule_editor.gui.main_window_cube_math import MainWindowCubeMathMixin
from molecule_editor.gui.main_window_surface_map import MainWindowSurfaceMapMixin
from molecule_editor.gui.main_window_constants import (
    FREQUENCY_ROLE,
    GAUSSIAN_JOB_TYPE_LABELS,
    PERIODIC_TABLE_POSITIONS,
    SUMMARY_ROLE,
    TD_STATE_ROLE,
    TREE_KIND_ROLE,
    Snapshot,
)

class MainWindow(MainWindowWorkflowMixin, MainWindowInputEventsMixin, MainWindowTreeSelectionMixin, MainWindowFileActionsMixin, MainWindowCameraPolicyMixin, MainWindowStartupMixin, MainWindowVisualSettingsMixin, MainWindowCrystalSettingsMixin, MainWindowCrystalOverlaySettingsMixin, MainWindowAnalysisSettingsMixin, MainWindowSettingsScopeBulkMixin, MainWindowDiagnosticsMixin, MainWindowViewStateMixin, MainWindowStatusMixin, MainWindowCubeMathMixin, MainWindowSurfaceMapMixin, MainWindowMoAnalysisMixin, CrystalActionsMixin, OverlayActionsMixin, ExportActionsMixin, CalculationBrowserMixin, WorkspaceManagerMixin, QtWidgets.QMainWindow):
    # Stage20 compatibility shims: keep these methods visible directly on
    # MainWindow even when crystal dialog helpers are refactored between mixins.
    def show_crystal_read_warnings(self) -> None:
        CrystalActionsMixin.show_crystal_read_warnings(self)

    def show_crystal_metadata_dialog(self) -> None:
        CrystalActionsMixin.show_crystal_metadata_dialog(self)

    def __init__(self) -> None:
        _startup_init_started = startup_timer()
        _startup_stage = startup_timer()
        super().__init__()
        startup_duration("main_window.qmain_window_base", _startup_stage)
        _startup_stage = startup_timer()
        self._initialize_window_chrome()
        startup_duration("main_window.window_chrome", _startup_stage)
        _startup_stage = startup_timer()
        self._initialize_document_startup_state()
        self._initialize_workflow_state()
        self._initialize_file_loading_state()
        self._edit_history = GeometryEditHistory()
        # Backward-compatible aliases kept while MainWindow is gradually split
        # into feature-specific controllers/mixins.  New code should use
        # self._edit_history or _push_specific_undo_snapshot().
        self._undo: Dict[int, List[Snapshot]] = self._edit_history.undo
        self._redo: Dict[int, List[Snapshot]] = self._edit_history.redo
        self._coordinate_text_updating = False
        self._coordinate_apply_timer = QtCore.QTimer(self)
        self._coordinate_apply_timer.setSingleShot(True)
        self._coordinate_apply_timer.timeout.connect(self._apply_coordinate_text_from_timer)
        self._active_live_spin: Optional[QtWidgets.QDoubleSpinBox] = None
        self._active_live_molecule: Optional[Molecule] = None
        self._active_live_original_snapshot: Optional[Snapshot] = None
        self._edit_mode_enabled = False
        self._build_mode_enabled = False
        self._force_arrows_enabled = False
        self._force_arrow_scale_mode = "normalized"
        self._force_arrow_absolute_scale = 100.0
        self._force_arrow_max_length = 3.0
        self._vibration_arrow_scale_mode = "normalized"
        self._vibration_arrow_absolute_scale = 1.0
        self._vibration_arrow_max_length = 2.0
        self._dipole_arrow_enabled = False
        self._dipole_arrow_scale = 0.35
        self._dipole_arrow_max_length = 8.0
        self._animation_timer = QtCore.QTimer(self)
        self._animation_timer.timeout.connect(self._advance_gaussian_animation)
        self._animation_molecules: List[Molecule] = []
        self._animation_index = 0
        self._animation_direction = 1
        self._animation_playback_mode = "loop"
        self._animation_reverse = False
        self._animation_speed = 40
        self._animation_tree_marker_item: Optional[QtWidgets.QTreeWidgetItem] = None
        self._animation_tree_marker_font: Optional[QtGui.QFont] = None
        self._animation_tree_marker_background: Optional[QtGui.QBrush] = None
        self._tool_animation_button: Optional[QtWidgets.QPushButton] = None
        self._tool_animation_mode_combo: Optional[QtWidgets.QComboBox] = None
        self._tool_animation_reverse_box: Optional[QtWidgets.QCheckBox] = None
        self._tool_animation_speed_spin: Optional[QtWidgets.QSpinBox] = None
        self._updating_tool_animation_controls = False
        self._vibration_timer = QtCore.QTimer(self)
        self._vibration_timer.timeout.connect(self._advance_frequency_animation)
        self._vibration_molecule: Optional[Molecule] = None
        self._vibration_vectors: List[Tuple[float, float, float]] = []
        self._vibration_original_positions: List[Tuple[float, float, float]] = []
        self._vibration_phase = 0.0
        self._vibration_direction_arrows_enabled = False
        self._energy_plot_dialogs: List[PlotDialog] = []
        self._orbital_analysis_dialogs: List[OrbitalAnalysisDialog] = []
        self._volume_manager_model = None
        self._volume_manager_dialog = None
        self._calculation_setup_dialog: Optional[CalculationSetupDialog] = None
        self._structure_builder_dialog: Optional[StructureBuilderDialog] = None
        self._structure_builder_active_tool: Optional[str] = None
        self._suppress_structure_builder_close_mode_sync = False
        self._suppress_tree_selection_update = False
        self._initialize_input_event_startup_state()
        startup_duration("main_window.state_init", _startup_stage)

        _startup_stage = startup_timer()
        self.view = LazyMoleculeViewHost(self)
        self._vtk_prewarm_controller = VtkPrewarmController(
            self.view,
            self,
            policy=self.preferences.general.vtk_prewarm_policy,
        )
        self._connect_application_shutdown()
        self.view.display_mode = self.preferences.visual.display_mode
        self.view.color_mode = self.preferences.visual.color_mode
        self.view.style_mode = self.preferences.visual.style_mode
        self.view.bond_order_display_mode = self.preferences.visual.bond_order_display_mode
        self.view.set_camera_projection_mode(self.preferences.visual.camera_projection_mode, render=False)
        self.view.outline_emphasis_enabled = self.preferences.visual.outline_emphasis_enabled
        self.view.set_rotation_sensitivity(self.preferences.visual.rotation_sensitivity)
        self.view.set_rotation_mouse_button(self.preferences.visual.rotation_mouse_button)
        self.view.set_wheel_zoom_factor(self.preferences.visual.wheel_zoom_factor)
        self.view.begin_edit_callback = self._push_undo_snapshot
        self.view.atom_click_edit_callback = self._handle_structure_builder_atom_click
        self.view.molecule_modified.connect(self._on_molecule_modified)
        self.view.selection_changed.connect(self._on_view_selection_changed)
        self.view.view_center_changed.connect(self._on_view_center_changed)
        self.view.view_initialized.connect(self._on_lazy_molecule_view_initialized)
        startup_duration("main_window.vtk_view", _startup_stage)
        _startup_stage = startup_timer()
        self.measurement_panel = None
        startup_duration("main_window.measurement_panel", _startup_stage, deferred=True)

        _startup_stage = startup_timer()
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(["読み込み済みファイル"])
        self.tree.setMinimumWidth(48)
        self._initialize_tree_selection_coalescing()
        self.tree.installEventFilter(self)
        self.tree.viewport().installEventFilter(self)
        self.tree.currentItemChanged.connect(self._on_tree_current_item_changed)
        self._install_settings_scope_tree_context_menu()
        self._install_workflow_view_context_menu()
        startup_duration("main_window.file_tree", _startup_stage)

        _startup_stage = startup_timer()
        left = QtWidgets.QWidget()
        left.setMinimumWidth(56)
        left_layout = QtWidgets.QVBoxLayout(left)
        left_layout.setContentsMargins(4, 4, 4, 0)
        left_layout.setSpacing(4)

        self.left_vertical_splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        self.left_vertical_splitter.setChildrenCollapsible(False)
        self.left_vertical_splitter.setHandleWidth(6)

        self.tool_scroll = QtWidgets.QScrollArea()
        self.tool_scroll.setWidgetResizable(True)
        self.tool_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tool_scroll.setMinimumHeight(72)
        self.tool_area_widget = QtWidgets.QWidget()
        self.tool_area_widget.setMinimumWidth(0)
        self.tool_area_widget.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        self.tool_area_layout = QtWidgets.QVBoxLayout(self.tool_area_widget)
        self.tool_area_layout.setContentsMargins(6, 6, 6, 6)
        self.tool_area_layout.setSpacing(6)
        self.tool_scroll.setWidget(self.tool_area_widget)

        self.structure_scope_widget = QtWidgets.QWidget()
        self.structure_scope_widget.setObjectName("structure_scope_widget")
        self.structure_scope_widget.setMinimumHeight(30)
        self.structure_scope_widget.setMaximumHeight(46)
        scope_layout = QtWidgets.QHBoxLayout(self.structure_scope_widget)
        scope_layout.setContentsMargins(4, 2, 4, 2)
        scope_layout.setSpacing(4)
        self.structure_scope_override_box = QtWidgets.QCheckBox("個別設定を有効")
        self.structure_scope_override_box.setObjectName("structure_scope_override_box")
        self.structure_scope_status_label = QtWidgets.QLabel("現在: 全体設定に追従")
        self.structure_scope_status_label.setObjectName("structure_scope_status_label")
        self.structure_scope_status_label.setWordWrap(True)
        scope_layout.addWidget(self.structure_scope_override_box)
        scope_layout.addWidget(self.structure_scope_status_label, 1)
        self.structure_scope_override_box.toggled.connect(self._on_structure_scope_override_toggled)

        self.view_camera_policy_widget = QtWidgets.QWidget()
        self.view_camera_policy_widget.setMinimumHeight(30)
        self.view_camera_policy_widget.setMaximumHeight(38)
        policy_layout = QtWidgets.QHBoxLayout(self.view_camera_policy_widget)
        policy_layout.setContentsMargins(4, 2, 4, 2)
        policy_layout.setSpacing(4)
        policy_label = QtWidgets.QLabel("視点:")
        policy_label.setToolTip("ツリーでファイルを切り替えたときのズーム/視点の扱いを選びます。")
        self.view_camera_policy_combo = QtWidgets.QComboBox()
        for mode in VIEW_CAMERA_POLICY_MODES:
            self.view_camera_policy_combo.addItem(VIEW_CAMERA_POLICY_LABELS[mode], mode)
        policy_value = self.preferences.visual.view_camera_policy
        policy_index = self.view_camera_policy_combo.findData(policy_value)
        if policy_index < 0:
            policy_index = self.view_camera_policy_combo.findData("per_file")
        if policy_index >= 0:
            self.view_camera_policy_combo.setCurrentIndex(policy_index)
        self.view_camera_policy_combo.setToolTip("切替時に視点をリセットするか、ファイル別に保存するか、ズームを全ファイルで共有するかを選びます。")
        self.view_camera_policy_combo.currentIndexChanged.connect(self._on_view_camera_policy_changed)
        policy_layout.addWidget(policy_label)
        policy_layout.addWidget(self.view_camera_policy_combo, 1)

        self.left_vertical_splitter.addWidget(self.tree)
        self.left_vertical_splitter.addWidget(self.structure_scope_widget)
        self.left_vertical_splitter.addWidget(self.view_camera_policy_widget)
        self.left_vertical_splitter.addWidget(self.tool_scroll)
        self.left_vertical_splitter.setStretchFactor(0, 1)
        self.left_vertical_splitter.setStretchFactor(1, 0)
        self.left_vertical_splitter.setStretchFactor(2, 0)
        self.left_vertical_splitter.setStretchFactor(3, 0)
        self.left_vertical_splitter.setSizes([510, 40, 34, 220])
        left_layout.addWidget(self.left_vertical_splitter, 1)
        startup_duration("main_window.left_panel", _startup_stage)

        _startup_stage = startup_timer()
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self.view, "分子表示")
        self._side_tab_pages: dict[int, QtWidgets.QWidget] = {}
        self._side_tab_initialized: set[int] = set()
        self.coordinate_editor = None
        self.apply_coordinate_button = None
        self.reload_coordinate_button = None
        self.coordinate_format_combo = None
        self.coordinate_all_structures_check = None
        self.summary_text = None
        self.calculation_text = None
        # Keep the file list on the UI font. The fixed-width font is needed
        # only in the lazy coordinate, summary and calculation text widgets.
        self._side_text_font = QtGui.QFont("Cascadia Mono", 10)
        self._side_text_font.setStyleHint(QtGui.QFont.StyleHint.Monospace)
        self._side_text_font.setFixedPitch(True)
        for index, label in enumerate(("座標情報", "サマリ", "計算結果"), start=1):
            page = QtWidgets.QWidget()
            page.setObjectName(f"deferredSideTab_{index}")
            self._side_tab_pages[index] = page
            self.tabs.addTab(page, label)
        self.tabs.currentChanged.connect(self._on_side_text_tab_changed)
        startup_duration("main_window.side_tabs", _startup_stage, deferred_content=True)

        self.structure_edit_panel = None
        _startup_stage = startup_timer()

        right = QtWidgets.QWidget()
        right.setMinimumWidth(96)
        right_layout = QtWidgets.QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(4)
        right_layout.addWidget(self.tabs, 1)

        self.main_splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.main_splitter.addWidget(left)
        self.main_splitter.addWidget(right)
        self.main_splitter.setCollapsible(0, False)
        self.main_splitter.setCollapsible(1, False)
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)
        self.main_splitter.setSizes([320, 1100])
        self.setCentralWidget(self.main_splitter)
        startup_duration("main_window.central_splitter", _startup_stage)

        _startup_stage = startup_timer()
        self._create_actions()
        try:
            self._apply_shortcut_preferences(getattr(getattr(self, "preferences", None), "shortcuts", None).overrides)
        except Exception:
            pass
        startup_duration("main_window.actions", _startup_stage)
        _startup_stage = startup_timer()
        prepare_main_window_action_icon_metadata(self)
        apply_toolbar_icons_to_main_window_actions(self)
        startup_duration("main_window.icons", _startup_stage, scope="toolbar_only")
        _startup_stage = startup_timer()
        self._create_menus()
        install_deferred_main_window_menu_icons(self)
        startup_duration("main_window.menus", _startup_stage, menu_icons_deferred=True)
        _startup_stage = startup_timer()
        install_registered_main_window_actions(self)
        startup_duration("main_window.action_registry", _startup_stage)
        _startup_stage = startup_timer()
        self._create_toolbar()
        startup_duration("main_window.toolbar", _startup_stage)
        _startup_stage = startup_timer()
        self._drop_event_widgets = {
            self,
            self.tree,
            self.tree.viewport(),
            self.tabs,
            self.view,
        }
        self._install_file_drop_support()
        startup_duration("main_window.drop_support", _startup_stage)
        _startup_stage = startup_timer()
        self._update_actions_enabled()
        startup_duration("main_window.actions_enabled", _startup_stage)
        _startup_stage = startup_timer()
        self._first_show_deferred_ui_scheduled = False
        self._initial_tool_area_requested = False
        startup_duration("main_window.initial_tool_area", _startup_stage, deferred=True)
        _startup_stage = startup_timer()
        self._sync_structure_scope_widget()
        startup_duration("main_window.scope_sync", _startup_stage)
        _startup_stage = startup_timer()
        self._install_native_status_widget()
        startup_duration("main_window.native_status", _startup_stage)
        _startup_stage = startup_timer()
        self._show_ready_status()
        startup_duration("main_window.ready_status", _startup_stage)
        self._restore_persistent_ui_state()
        startup_duration("main_window.init_total", _startup_init_started)

    def _ensure_measurement_panel(self):  # noqa: ANN201
        panel = getattr(self, "measurement_panel", None)
        if panel is not None:
            return panel
        with startup_span("main_window.measurement_panel_deferred"):
            from molecule_editor.gui.measurement_panel import MeasurementPanel

            panel = MeasurementPanel(self.view, self)
            panel.setVisible(False)
            self.measurement_panel = panel
        return panel

    def _ensure_side_tab_content(self, index: int) -> None:
        index = int(index)
        if index not in {1, 2, 3} or index in self._side_tab_initialized:
            return
        page = self._side_tab_pages[index]
        with startup_span("main_window.side_tab_content", tab_index=index):
            layout = QtWidgets.QVBoxLayout(page)
            layout.setContentsMargins(4, 4, 4, 4)
            if index == 1:
                self.coordinate_editor = QtWidgets.QPlainTextEdit()
                self.coordinate_editor.setPlaceholderText(
                    "選択した形式で座標を表示します。座標適用時はXYZ、Gaussian orientation、PDB、MOL、SDF、MOL2、CIF、一般座標行を自動判定します。"
                )
                self.coordinate_editor.textChanged.connect(self._on_coordinate_text_changed)
                self.apply_coordinate_button = QtWidgets.QPushButton("座標を適用")
                self.reload_coordinate_button = QtWidgets.QPushButton("表示中の分子から再読み込み")
                self.coordinate_format_combo = QtWidgets.QComboBox()
                self.coordinate_format_combo.setObjectName("coordinate_format_combo")
                self.coordinate_format_combo.setToolTip(
                    "座標情報タブの表示形式を選択します。座標適用時の入力判定は常に自動です。"
                )
                for fmt in COORDINATE_TEXT_FORMATS:
                    self.coordinate_format_combo.addItem(fmt.label, fmt.key)
                current = self.coordinate_format_combo.findData(getattr(self, "_coordinate_text_format", "xyz"))
                if current >= 0:
                    self.coordinate_format_combo.setCurrentIndex(current)
                self.coordinate_format_combo.currentIndexChanged.connect(self.on_coordinate_format_changed)
                self.coordinate_all_structures_check = QtWidgets.QCheckBox("全構造を連結XYZで表示")
                self.coordinate_all_structures_check.setObjectName("coordinate_all_structures_check")
                self.coordinate_all_structures_check.setToolTip("複数構造ファイルの親ノードを選択したときだけ使用できます。")
                self.coordinate_all_structures_check.setEnabled(False)
                self.coordinate_all_structures_check.toggled.connect(self.on_coordinate_all_structures_toggled)
                self.apply_coordinate_button.clicked.connect(self.apply_coordinate_text)
                self.reload_coordinate_button.clicked.connect(self.refresh_coordinate_text)
                buttons = QtWidgets.QHBoxLayout()
                buttons.addWidget(self.apply_coordinate_button)
                buttons.addWidget(self.reload_coordinate_button)
                buttons.addWidget(QtWidgets.QLabel("表示形式:"))
                buttons.addWidget(self.coordinate_format_combo)
                buttons.addWidget(self.coordinate_all_structures_check)
                buttons.addStretch(1)
                layout.addLayout(buttons)
                layout.addWidget(self.coordinate_editor, 1)
                self.coordinate_editor.setFont(self._side_text_font)
                self._install_plain_text_context_menu(self.coordinate_editor, read_only=False)
            elif index == 2:
                self.summary_text = QtWidgets.QPlainTextEdit()
                self.summary_text.setReadOnly(True)
                self.summary_text.setFont(self._side_text_font)
                self._install_plain_text_context_menu(self.summary_text, read_only=True)
                layout.addWidget(self.summary_text, 1)
            else:
                self.calculation_text = QtWidgets.QPlainTextEdit()
                self.calculation_text.setReadOnly(True)
                self.calculation_text.setPlaceholderText(
                    "Gaussian/ORCA/Molden/Cubeなどの計算結果情報を表示します。"
                )
                self.calculation_text.setFont(self._side_text_font)
                self._install_plain_text_context_menu(self.calculation_text, read_only=True)
                layout.addWidget(self.calculation_text, 1)
            self._side_tab_initialized.add(index)

    def _schedule_first_show_deferred_ui(self) -> None:
        if self._first_show_deferred_ui_scheduled:
            return
        self._first_show_deferred_ui_scheduled = True
        QtCore.QTimer.singleShot(0, self._complete_first_show_deferred_ui)

    def _complete_first_show_deferred_ui(self) -> None:
        startup_mark("main_window.first_show_complete")
        try:
            from molecule_editor.gui.window_ui_state import restore_pending_workspace_tab
            restore_pending_workspace_tab(self)
        except Exception:
            pass
        if not self._initial_tool_area_requested:
            self._initial_tool_area_requested = True
            with startup_span("main_window.initial_tool_area_deferred"):
                request = getattr(self, "_request_tool_area_update", None)
                if callable(request):
                    request(None, reason="startup_after_first_show")
                else:
                    self._update_tool_area(None)
        controller = getattr(self, "_vtk_prewarm_controller", None)
        if controller is not None:
            controller.schedule_after_first_show()

    def _on_lazy_molecule_view_initialized(self, concrete_view: object) -> None:
        """Attach late-created QVTK widgets to MainWindow input plumbing."""

        self._refresh_native_status_widget()
        targets = {concrete_view, getattr(concrete_view, "vtk_widget", None)}
        for target in targets:
            if target is None:
                continue
            self._drop_event_widgets.add(target)
            self._enable_file_drop_on_widget(target)

    # ------------------------------------------------------------------
    # Actions / menus / toolbar
    # ------------------------------------------------------------------
    def _create_actions(self) -> None:
        create_main_window_actions(self)

    def _help_controller_instance(self) -> HelpController:
        controller = getattr(self, "_help_controller", None)
        if controller is None:
            controller = HelpController(self)
            self._help_controller = controller
        return controller

    def show_context_help(self) -> None:
        self._help_controller_instance().show_context_help()

    def show_shortcuts_help(self) -> None:
        self._help_controller_instance().show_topic("keyboard_shortcuts")

    def show_user_manual(self) -> None:
        self._help_controller_instance().show_topic("user_manual")

    def show_workflow_help_topic(self, topic_id: str = "quick_start") -> None:
        self._help_controller_instance().show_topic(topic_id)

    def _reset_view_interaction_after_menu(self) -> None:
        try:
            self.view.reset_interaction_state(after_menu=True)
        except TypeError:
            try:
                self.view.reset_interaction_state()
            except Exception:
                pass
        except Exception:
            pass

    def _make_stable_combo(self) -> StableComboBox:
        combo = StableComboBox(self)
        combo.set_popup_reset_callback(self._reset_view_interaction_after_menu)
        combo.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToContents)
        return combo

    def _apply_combo_value_after_popup(self, combo: QtWidgets.QComboBox, setter) -> None:  # noqa: ANN001
        value = combo.currentData()
        QtCore.QTimer.singleShot(0, lambda v=value: setter(v))

    def _add_radio_submenu(
        self,
        parent_menu: QtWidgets.QMenu,
        title: str,
        values,  # noqa: ANN001
        labels: dict,
        current_value: str,
        setter,  # noqa: ANN001
    ) -> QtGui.QActionGroup:
        submenu = parent_menu.addMenu(title)
        group = QtGui.QActionGroup(self)
        group.setExclusive(True)
        for value in values:
            action = QtGui.QAction(labels[value], self)
            action.setCheckable(True)
            action.setData(value)
            if value == current_value:
                action.setChecked(True)
            action.triggered.connect(lambda checked=False, v=value: setter(v))
            group.addAction(action)
            submenu.addAction(action)
        return group

    def _add_toolbar_combo(
        self,
        toolbar: QtWidgets.QToolBar,
        label: str,
        values,  # noqa: ANN001
        labels: dict,
        current_value: str,
        setter,  # noqa: ANN001
    ) -> QtWidgets.QComboBox:
        combo = self._make_stable_combo()
        for value in values:
            combo.addItem(labels[value], value)
        index = combo.findData(current_value)
        if index >= 0:
            combo.setCurrentIndex(index)
        combo.activated.connect(lambda _index, c=combo, s=setter: self._apply_combo_value_after_popup(c, s))
        toolbar.addWidget(QtWidgets.QLabel(label))
        toolbar.addWidget(combo)
        return combo

    @staticmethod
    def _set_actions_enabled(actions, enabled: bool) -> None:  # noqa: ANN001
        for action in actions:
            action.setEnabled(enabled)

    @staticmethod
    def _set_action_groups_enabled(groups, enabled: bool) -> None:  # noqa: ANN001
        for group in groups:
            for action in group.actions():
                action.setEnabled(enabled)

    def _create_menus(self) -> None:
        create_main_window_menus(self)

    def _create_toolbar(self) -> None:
        toolbar = self.addToolBar("メイン")
        toolbar.setObjectName("mainToolBar")
        toolbar.setMovable(False)
        apply_icon_only_toolbar_policy(toolbar, ICON_ONLY_MAIN_TOOLBAR_ACTIONS)
        toolbar.addAction(self.open_action)
        toolbar.addAction(self.save_image_action)
        toolbar.addAction(self.copy_image_action)
        toolbar.addSeparator()
        toolbar.addAction(self.edit_mode_action)
        toolbar.addAction(self.build_mode_action)
        toolbar.addAction(self.builder_delete_atom_action)
        toolbar.addAction(self.builder_valence_up_action)
        toolbar.addAction(self.builder_valence_down_action)
        toolbar.addAction(self.quick_clean_action)
        toolbar.addSeparator()

        self.display_combo = self._add_toolbar_combo(
            toolbar,
            "  モデル: ",
            DISPLAY_MODES,
            DISPLAY_MODE_LABELS,
            self.view.display_mode,
            self._set_display_mode,
        )
        self.style_combo = self._add_toolbar_combo(
            toolbar,
            "  スタイル: ",
            STYLE_MODES,
            STYLE_MODE_LABELS,
            self.view.style_mode,
            self._set_style_mode,
        )
        self.bond_order_display_combo = self._add_toolbar_combo(
            toolbar,
            "  結合: ",
            BOND_ORDER_DISPLAY_MODES,
            BOND_ORDER_DISPLAY_MODE_LABELS,
            self.view.bond_order_display_mode,
            self._set_bond_order_display_mode,
        )
        self.camera_projection_combo = self._add_toolbar_combo(
            toolbar,
            "  カメラ: ",
            CAMERA_PROJECTION_MODES,
            CAMERA_PROJECTION_LABELS,
            self.view.camera_projection_mode,
            self._set_camera_projection_mode,
        )
        self.label_combo = self._add_toolbar_combo(
            toolbar,
            "  ラベル: ",
            list(ATOM_LABEL_MODE_LABELS.keys()),
            ATOM_LABEL_MODE_LABELS,
            self.view.atom_label_mode,
            self._set_atom_label_mode,
        )

    # ------------------------------------------------------------------
    # File operations
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Stage 10: publication/export helpers and visual presets
    # ------------------------------------------------------------------

    def _builder_tool_action_map(self) -> dict[str, QtGui.QAction]:
        return {
            "delete_atom": self.builder_delete_atom_action,
            "add_hydrogen": self.builder_valence_up_action,
            "remove_hydrogen": self.builder_valence_down_action,
        }

    def _sync_builder_tool_actions(self) -> None:
        # 1.1.71: toolbar check state primarily follows explicit BuilderMode.
        # Keep the legacy active-tool string as a compatibility input for tests
        # and for StructureBuilderDialog signal paths that report tool state.
        active_tool = self._structure_builder_active_tool if self._build_mode_enabled else None
        active_mode = getattr(self, "current_builder_mode", None)
        if active_tool and hasattr(self, "_builder_mode_for_structure_builder_tool"):
            active_mode = self._builder_mode_for_structure_builder_tool(active_tool)
        for tool, action in self._builder_tool_action_map().items():
            expected_mode = self._builder_mode_for_structure_builder_tool(tool) if hasattr(self, "_builder_mode_for_structure_builder_tool") else tool
            action.blockSignals(True)
            action.setChecked(active_mode == expected_mode if active_mode is not None else active_tool == tool)
            action.blockSignals(False)

    def _set_builder_tool_actions_enabled(self, enabled: bool) -> None:
        self._set_actions_enabled(tuple(self._builder_tool_action_map().values()), bool(enabled))
        self._sync_builder_tool_actions()

    def activate_structure_builder_tool(self, tool: str) -> None:
        tool = str(tool or "")
        if tool not in self._builder_tool_action_map():
            return
        if not self._document_capabilities().build_tools_enabled:
            self.statusBar().showMessage("構造ビルダー: この構造では編集できません", 3000)
            self._sync_builder_tool_actions()
            return

        was_build_mode_enabled = self._build_mode_enabled
        if not self._build_mode_enabled:
            self._set_build_mode(True)
        else:
            self.show_structure_builder()

        dialog = self._structure_builder_dialog
        if dialog is None:
            self._sync_builder_tool_actions()
            return

        current_tool = dialog.active_tool() if hasattr(dialog, "active_tool") else None
        if was_build_mode_enabled and current_tool == tool:
            dialog.set_active_tool(None, emit=True)
        else:
            dialog.set_active_tool(tool, emit=True)
        self._sync_builder_tool_actions()

    def show_structure_builder(self) -> None:
        if not self._build_mode_enabled:
            self._set_build_mode(True)
            return
        if self._structure_builder_dialog is not None and self._structure_builder_dialog.isVisible():
            self._structure_builder_dialog.raise_()
            self._structure_builder_dialog.activateWindow()
            return

        from molecule_editor.gui.busy_context import busy_status

        with busy_status(self, "構造ビルダーUIを読み込み中..."):
            from molecule_editor.gui.structure_builder import StructureBuilderDialog

            dialog = StructureBuilderDialog(
                self,
                template_path=getattr(getattr(getattr(self, "preferences", None), "builder", None), "template_path", ""),
            )
        self._structure_builder_dialog = dialog

        def clear_dialog_ref() -> None:
            if self._structure_builder_dialog is dialog:
                self._structure_builder_dialog = None
                self._structure_builder_active_tool = None
                self._sync_builder_tool_actions()
                if self._is_closing or self._suppress_structure_builder_close_mode_sync:
                    return
                if self._build_mode_enabled:
                    self._set_build_mode(False)
                if self.view.molecule is not None:
                    self._set_edit_mode(True)

        dialog.toolActionRequested.connect(self._on_structure_builder_tool_requested)
        dialog.undoRequested.connect(self.undo)
        dialog.redoRequested.connect(self.redo)
        dialog.finished.connect(lambda _result: clear_dialog_ref())
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        self.statusBar().showMessage(
            "構造ビルダー: ビルディングブロックを選択し、分子中の原子をクリックしてください",
            5000,
        )

    def _close_structure_builder_dialog(self, *, sync_modes_on_close: bool = True) -> None:
        dialog = self._structure_builder_dialog
        if dialog is None:
            self._structure_builder_active_tool = None
            return

        previous_suppression = self._suppress_structure_builder_close_mode_sync
        if not sync_modes_on_close:
            self._suppress_structure_builder_close_mode_sync = True
        try:
            try:
                dialog.close()
            except RuntimeError:
                # The underlying Qt object may already have been destroyed.
                if self._structure_builder_dialog is dialog:
                    self._structure_builder_dialog = None
                self._structure_builder_active_tool = None
            except Exception:
                try:
                    dialog.preview_view.shutdown_vtk()
                except Exception:
                    pass
                if self._structure_builder_dialog is dialog:
                    self._structure_builder_dialog = None
                self._structure_builder_active_tool = None
        finally:
            if not sync_modes_on_close:
                self._suppress_structure_builder_close_mode_sync = previous_suppression

    def _delete_atom_indices(self, indices: List[int], message_prefix: str = "原子削除") -> bool:
        mol = self.view.molecule
        if mol is None:
            return False
        selected = sorted({int(idx) for idx in indices if 0 <= int(idx) < len(mol.atoms)})
        if not selected:
            return False

        from molecule_editor.builder.commands import delete_atoms_command

        if not self._commit_geometry_command(delete_atoms_command(selected, title=message_prefix)):
            return False
        self.view.selected_atoms = []
        self._refresh_side_texts()
        self._update_tree_for_molecule(mol)
        self.statusBar().showMessage(f"{message_prefix}: {len(selected)} 個の原子を削除しました", 3000)
        return True

    def _view_should_follow_builder_growth(self) -> bool:
        """Return True when builder growth should recenter the view.

        If the user has panned the view or translated the molecule away from the
        current focal point, preserve that deliberate offset.  Otherwise keep
        structure-builder additions centered as the molecule grows.
        """
        try:
            return bool(self.view.view_is_centered_on_molecule())
        except Exception:
            return False

    def _finish_structure_builder_geometry_edit(self, mol: Molecule, *, auto_center: bool) -> None:
        self.view.selected_atoms = []
        self.view.update_geometry_after_edit()
        if auto_center:
            self.view.center_on_molecule()
        self._refresh_side_texts()
        self._update_tree_for_molecule(mol)

    def _apply_structure_builder_tool_to_indices(self, tool: str, indices: List[int]) -> bool:
        mol = self.view.molecule
        if mol is None:
            return False
        valid = [int(idx) for idx in indices if 0 <= int(idx) < len(mol.atoms)]
        if not valid:
            return False

        if tool == "delete_atom":
            return self._delete_atom_indices(valid, "構造ビルダー")

        if tool == "add_hydrogen":
            auto_center = self._view_should_follow_builder_growth()
            result = {"count": 0}
            from molecule_editor.gui.structure_builder import add_hydrogen_to_atom

            from molecule_editor.builder.commands import add_hydrogen_command

            command = add_hydrogen_command(valid, add_hydrogen_to_atom, result=result)
            if not self._commit_geometry_command(command):
                return False
            self._finish_structure_builder_geometry_edit(mol, auto_center=auto_center)
            self.statusBar().showMessage(f"構造ビルダー: {result['count']} 個の価数アップを行いました", 3000)
            return True

        if tool == "remove_hydrogen":
            result = {"count": 0}
            from molecule_editor.gui.structure_builder import remove_hydrogen_from_atom

            from molecule_editor.builder.commands import remove_hydrogen_command

            command = remove_hydrogen_command(valid, remove_hydrogen_from_atom, result=result)
            if not self._commit_geometry_command(command):
                self.statusBar().showMessage("構造ビルダー: 削除できる末端水素がありません", 3000)
                return False
            self.view.selected_atoms = []
            self._refresh_side_texts()
            self._update_tree_for_molecule(mol)
            self.statusBar().showMessage(f"構造ビルダー: {result['count']} 個の価数ダウンを行いました", 3000)
            return True

        return False

    def _on_structure_builder_tool_requested(self, tool: str) -> None:
        tool = str(tool or "")
        if not tool:
            self._structure_builder_active_tool = None
            if hasattr(self, "set_builder_mode"):
                self.set_builder_mode(self._builder_mode_for_structure_builder_tool(None), announce=False)
            self._sync_builder_tool_actions()
            self.statusBar().showMessage("構造ビルダー: 部分構造付加モード", 3000)
            return

        self._structure_builder_active_tool = tool
        if hasattr(self, "set_builder_mode"):
            if not self.set_builder_mode(self._builder_mode_for_structure_builder_tool(tool), announce=False):
                self._structure_builder_active_tool = None
                self._sync_builder_tool_actions()
                return
        self._sync_builder_tool_actions()
        labels = {
            "delete_atom": "原子削除",
            "add_hydrogen": "価数アップ",
            "remove_hydrogen": "価数ダウン",
        }
        label = labels.get(tool, tool)

        # Apply immediately to the current selection, while keeping the tool
        # active so the next atom click performs the same operation.
        selected = list(self.view.selected_atoms)
        changed = self._apply_structure_builder_tool_to_indices(tool, selected) if selected else False
        if changed:
            self.statusBar().showMessage(f"構造ビルダー: {label}を適用しました。次にクリックした原子にも適用します。", 4000)
        else:
            self.statusBar().showMessage(f"構造ビルダー: {label}モード。対象原子をクリックしてください。", 4000)

    def _handle_structure_builder_atom_click(self, atom_index: int) -> bool:
        if not self._build_mode_enabled:
            return False
        dialog = self._structure_builder_dialog
        if dialog is None or not dialog.isVisible():
            return False
        mol = self.view.molecule
        if mol is None:
            self.statusBar().showMessage("構造ビルダー: 先に分子を読み込んでください", 3000)
            return True

        active_tool = dialog.active_tool() if hasattr(dialog, "active_tool") else None
        if active_tool is None:
            # No Structure Builder button is active.  Do not consume the click;
            # let the main VTK view perform its normal atom selection.
            return False

        if active_tool in {"delete_atom", "add_hydrogen", "remove_hydrogen"}:
            self._apply_structure_builder_tool_to_indices(active_tool, [int(atom_index)])
            return True

        block = dialog.selected_block()
        selected_block_atom = dialog.selected_atom()
        leaving_hydrogen_index = (
            dialog.selected_leaving_hydrogen()
            if hasattr(dialog, "selected_leaving_hydrogen")
            else getattr(block, "leaving_hydrogen_index", None)
        )
        auto_center = self._view_should_follow_builder_growth()
        target_is_isolated_h = (
            mol.atoms[int(atom_index)].symbol.upper() == "H"
            and not any(int(atom_index) in {int(bond.i), int(bond.j)} for bond in mol.bonds)
        )

        from molecule_editor.gui.structure_builder import apply_building_block_to_atom

        from molecule_editor.builder.commands import attach_building_block_command

        command = attach_building_block_command(
            int(atom_index),
            block,
            selected_block_atom,
            apply_building_block_to_atom,
            leaving_hydrogen_index=leaving_hydrogen_index,
        )
        if not self._commit_geometry_command(command):
            return True

        # Do not leave selection highlights on the modified atom after builder
        # attachment.  The builder remains in command mode, not selection mode.
        self._finish_structure_builder_geometry_edit(mol, auto_center=auto_center)
        self.statusBar().showMessage(
            f"構造ビルダー: Atom {int(atom_index) + 1} を {block.name} の選択原子 {selected_block_atom + 1} で置換しました"
            + (
                f"（削除H {int(leaving_hydrogen_index) + 1}）"
                if leaving_hydrogen_index is not None and not target_is_isolated_h
                else ""
            ),
            4000,
        )
        return True

    def quick_clean_current_molecule(self) -> None:
        mol = self.view.molecule
        if mol is None:
            QtWidgets.QMessageBox.information(self, "クイッククリーニング", "先に分子を読み込んで選択してください。")
            return
        if len(mol.atoms) < 2:
            self.statusBar().showMessage("クイッククリーニング: 原子が1個以下のため処理をスキップしました", 3000)
            return

        original = self._snapshot(mol)
        original_positions = [atom.pos() for atom in mol.atoms]

        try:
            from molecule_editor.core.geometry_cleaner import quick_clean_geometry

            quick_positions, quick_report = quick_clean_geometry(mol, max_iterations=180, strength="normal")
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "クイッククリーニング", f"内蔵クイッククリーニングに失敗しました。\n\n{exc}")
            return

        if quick_positions.shape != (len(mol.atoms), 3):
            QtWidgets.QMessageBox.critical(self, "クイッククリーニング", "内蔵最適化結果の座標数が現在の分子と一致しません。")
            return
        if not quick_report.success:
            QtWidgets.QMessageBox.warning(
                self,
                "クイッククリーニング",
                "内蔵クイッククリーニングが十分に収束しませんでした。座標は変更しません。\n\n" + quick_report.message,
            )
            return

        final_positions = quick_positions
        rdkit_report = None
        rdkit_warning = ""
        refinement = str(
            getattr(getattr(getattr(self, "preferences", None), "builder", None), "quick_clean_refinement", "uff") or "uff"
        ).strip().lower()

        # Optional RDKit refinement follows the user default. The historical
        # behavior was UFF, so schema defaults preserve that unless changed.
        # Feed it the internally cleaned geometry, then restore the original
        # coordinates before applying the final result so undo history remains a
        # single operation and the live view is never left in an intermediate
        # state when RDKit cannot parameterize the structure.
        try:
            if refinement in {"uff", "mmff"}:
                for atom, pos in zip(mol.atoms, quick_positions):
                    atom.set_pos(pos)
                if refinement == "mmff":
                    from molecule_editor.core.geometry_cleaner import quick_clean_geometry_rdkit_mmff
                    rdkit_positions, rdkit_report = quick_clean_geometry_rdkit_mmff(mol, max_iterations=500)
                    label = "RDKit MMFF94"
                else:
                    from molecule_editor.core.geometry_cleaner import quick_clean_geometry_rdkit_uff
                    rdkit_positions, rdkit_report = quick_clean_geometry_rdkit_uff(mol, max_iterations=500)
                    label = "RDKit UFF"
                if rdkit_positions.shape != (len(mol.atoms), 3):
                    raise ValueError(f"{label} の最適化結果の座標数が現在の分子と一致しません。")
                if not rdkit_report.success:
                    raise ValueError(rdkit_report.message or f"{label} が収束しませんでした。")
                final_positions = rdkit_positions
        except Exception as exc:
            # RDKit refinement is optional. Keep the internally cleaned geometry
            # when a force field cannot parameterize the current structure.
            rdkit_warning = str(exc)
        finally:
            for atom, pos in zip(mol.atoms, original_positions):
                atom.set_pos(pos)

        if final_positions.shape != (len(mol.atoms), 3):
            QtWidgets.QMessageBox.critical(self, "クイッククリーニング", "最適化結果の座標数が現在の分子と一致しません。")
            return

        # Compare against the original coordinates, not the internal intermediate.
        max_displacement = 0.0
        try:
            import numpy as _np

            original_array = _np.asarray(original_positions, dtype=float)
            final_array = _np.asarray(final_positions, dtype=float)
            if original_array.shape == final_array.shape and original_array.size:
                max_displacement = float(_np.max(_np.linalg.norm(final_array - original_array, axis=1)))
        except Exception:
            max_displacement = float(max(quick_report.max_displacement, getattr(rdkit_report, "max_displacement", 0.0) or 0.0))

        if max_displacement < 1.0e-5:
            if rdkit_warning:
                self.statusBar().showMessage(
                    "クイッククリーニング: 変更はありません（RDKit UFF refinement はスキップ）", 4000
                )
            else:
                self.statusBar().showMessage("クイッククリーニング: 変更はありません", 3000)
            return

        self._push_specific_undo_snapshot(mol, original)
        for atom, pos in zip(mol.atoms, final_positions):
            atom.set_pos(pos)
        mol.modified = True
        self.view.update_geometry_after_edit()
        self._refresh_side_texts()
        self._update_tree_for_molecule(mol)

        if rdkit_warning:
            self.statusBar().showMessage(
                f"クイッククリーニング完了: 内蔵 {quick_report.iterations} step; "
                f"RDKit UFF refinement はスキップ; 最大移動 {max_displacement:.3f} Å",
                7000,
            )
        else:
            rdkit_message = getattr(rdkit_report, "message", "") if rdkit_report is not None else ""
            suffix = ""
            if rdkit_message and "完全収束していません" in rdkit_message:
                suffix = "（RDKit UFF 未収束）"
            self.statusBar().showMessage(
                f"クイッククリーニング完了{suffix}: 内蔵 {quick_report.iterations} step → RDKit UFF; "
                f"最大移動 {max_displacement:.3f} Å",
                7000,
            )

    # ------------------------------------------------------------------
    # Stage 3: construction / cleanup helpers
    # ------------------------------------------------------------------
    def _require_editable_molecule(self, title: str, *, require_edit_mode: bool = True) -> Optional[Molecule]:
        mol = self.view.molecule
        if mol is None:
            QtWidgets.QMessageBox.information(self, title, "先に通常分子を読み込んで選択してください。")
            return None
        try:
            require_geometry_editable(mol, title)
        except DocumentEditError:
            QtWidgets.QMessageBox.information(self, title, "この文書は直接編集できません。通常分子として抽出してから操作してください。")
            return None
        if require_edit_mode and not self._require_edit_mode():
            return None
        return mol

    def _terminal_hydrogen_parents(self, mol: Molecule, candidates: Optional[List[int]] = None) -> List[int]:
        candidate_set = set(candidates) if candidates is not None else set(range(len(mol.atoms)))
        parents: set[int] = set()
        for bond in mol.bonds:
            i, j = int(bond.i), int(bond.j)
            if i < 0 or j < 0 or i >= len(mol.atoms) or j >= len(mol.atoms):
                continue
            si = str(mol.atoms[i].symbol).upper()
            sj = str(mol.atoms[j].symbol).upper()
            if si == "H" and sj != "H" and j in candidate_set:
                parents.add(j)
            elif sj == "H" and si != "H" and i in candidate_set:
                parents.add(i)
        return sorted(parents)

    def _standard_valence_target(self, symbol: str) -> Optional[float]:
        symbol = str(symbol).strip()
        table = {
            "B": 3.0,
            "C": 4.0,
            "Si": 4.0,
            "N": 3.0,
            "P": 3.0,
            "O": 2.0,
            "S": 2.0,
            "F": 1.0,
            "Cl": 1.0,
            "Br": 1.0,
            "I": 1.0,
        }
        return table.get(symbol)

    def _current_valence_sum(self, mol: Molecule, atom_index: int) -> float:
        total = 0.0
        for bond in mol.bonds:
            if int(bond.i) == int(atom_index) or int(bond.j) == int(atom_index):
                total += float(bond_effective_valence_order(bond.order))
        return total

    def _apply_coordinate_array(self, mol: Molecule, positions, title: str, message: str) -> bool:  # noqa: ANN001
        try:
            import numpy as _np
            arr = _np.asarray(positions, dtype=float)
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, title, f"座標配列を解釈できませんでした。\n\n{exc}")
            return False
        if arr.shape != (len(mol.atoms), 3):
            QtWidgets.QMessageBox.warning(self, title, "結果の座標数が現在の分子と一致しません。")
            return False
        if not bool(_np.all(_np.isfinite(arr))):
            QtWidgets.QMessageBox.warning(self, title, "結果に不正な座標が含まれています。")
            return False
        original = self._snapshot(mol)
        old = _np.asarray([atom.pos() for atom in mol.atoms], dtype=float)
        if old.shape == arr.shape and old.size and float(_np.max(_np.linalg.norm(arr - old, axis=1))) < 1.0e-6:
            self.statusBar().showMessage(f"{title}: 変更はありません", 3000)
            return False
        self._push_specific_undo_snapshot(mol, original)
        for atom, pos in zip(mol.atoms, arr):
            atom.set_pos(pos)
        mol.modified = True
        self.view.update_geometry_after_edit()
        self._refresh_side_texts()
        self._update_tree_for_molecule(mol)
        self.statusBar().showMessage(message, 6000)
        return True

    def add_missing_hydrogens_current_molecule(self) -> None:
        mol = self._require_editable_molecule("水素を補完")
        if mol is None:
            return
        selected = valid_atom_indices(mol, self.view.selected_atoms)
        targets = selected if selected else list(range(len(mol.atoms)))
        original = self._snapshot(mol)
        from molecule_editor.gui.structure_builder import add_hydrogen_to_atom

        added = 0
        skipped = 0
        for idx in list(targets):
            if idx < 0 or idx >= len(mol.atoms):
                continue
            symbol = str(mol.atoms[idx].symbol).strip()
            if symbol.upper() == "H":
                continue
            target_valence = self._standard_valence_target(symbol)
            if target_valence is None:
                skipped += 1
                continue
            current = self._current_valence_sum(mol, idx)
            deficiency = int(max(0, round(target_valence - current)))
            # Do not add an unreasonable number of hydrogens to unusual or already
            # over-coordinated intermediates.  Detailed valence chemistry belongs
            # to later, charge-aware builders.
            deficiency = min(deficiency, 4)
            for _ in range(deficiency):
                if idx >= len(mol.atoms):
                    break
                if add_hydrogen_to_atom(mol, idx) is not None:
                    added += 1
        if added <= 0:
            self._restore_snapshot_data(mol, original, mark_modified=False)
            self.statusBar().showMessage("水素を追加できる標準原子価不足は見つかりませんでした", 4000)
            return
        self._push_specific_undo_snapshot(mol, original)
        mol.modified = True
        self.view.update_geometry_after_edit()
        self._refresh_side_texts()
        self._update_tree_for_molecule(mol)
        note = f"（未対応元素 {skipped} 件をスキップ）" if skipped else ""
        self.statusBar().showMessage(f"水素を{added}個補完しました{note}", 5000)

    def relayout_hydrogens_current_molecule(self) -> None:
        mol = self._require_editable_molecule("水素のみ再配置")
        if mol is None:
            return
        selected = valid_atom_indices(mol, self.view.selected_atoms)
        parents = self._terminal_hydrogen_parents(mol, selected if selected else None)
        if not parents:
            self.statusBar().showMessage("再配置対象の末端水素がありません", 3000)
            return
        original = self._snapshot(mol)
        for parent in parents:
            from molecule_editor.gui.structure_builder import relayout_terminal_hydrogens

            relayout_terminal_hydrogens(mol, parent)
        if self._snapshot(mol) == original:
            self.statusBar().showMessage("水素位置は変更されませんでした", 3000)
            return
        self._push_specific_undo_snapshot(mol, original)
        mol.modified = True
        self.view.update_geometry_after_edit()
        self._refresh_side_texts()
        self._update_tree_for_molecule(mol)
        self.statusBar().showMessage(f"{len(parents)} 個の重原子周りの末端水素を再配置しました", 5000)

    def generate_3d_current_molecule(self) -> None:
        mol = self._require_editable_molecule("RDKit ETKDGで3D構造生成")
        if mol is None:
            return
        if len(mol.atoms) < 2:
            self.statusBar().showMessage("原子が1個以下のため3D生成をスキップしました", 3000)
            return
        reply = QtWidgets.QMessageBox.question(
            self,
            "RDKit ETKDGで3D構造生成",
            "現在の座標をRDKit ETKDGで生成した3D座標に置き換えます。続行しますか？",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No,
        )
        if reply != QtWidgets.QMessageBox.Yes:
            return
        try:
            from molecule_editor.core.geometry_cleaner import rdkit_embed_geometry

            positions, report = rdkit_embed_geometry(mol)
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "RDKit ETKDGで3D構造生成", str(exc))
            return
        self._apply_coordinate_array(mol, positions, "RDKit ETKDGで3D構造生成", report.message)

    def conformer_search_dialog(self) -> None:
        mol = self._require_editable_molecule("コンフォマー生成")
        if mol is None:
            return
        if len(mol.atoms) < 2:
            self.statusBar().showMessage("原子が1個以下のため配座生成をスキップしました", 3000)
            return
        dialog = QtWidgets.QDialog(self)
        apply_app_icon(dialog)
        dialog.setWindowTitle("コンフォマー生成")
        layout = QtWidgets.QFormLayout(dialog)
        count_spin = QtWidgets.QSpinBox(dialog)
        count_spin.setRange(1, 200)
        count_spin.setValue(20)
        disable_wheel(count_spin)
        method_combo = QtWidgets.QComboBox(dialog)
        method_combo.addItem("MMFF94", "MMFF94")
        method_combo.addItem("UFF", "UFF")
        iter_spin = QtWidgets.QSpinBox(dialog)
        iter_spin.setRange(10, 5000)
        iter_spin.setValue(300)
        disable_wheel(iter_spin)
        layout.addRow("生成配座数", count_spin)
        layout.addRow("最適化", method_combo)
        layout.addRow("最大反復", iter_spin)
        layout.addRow(QtWidgets.QLabel("最低エネルギー配座で現在座標を置き換えます。"))
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setText("実行")
        buttons.button(QtWidgets.QDialogButtonBox.Cancel).setText("キャンセル")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        try:
            from molecule_editor.core.geometry_cleaner import rdkit_best_conformer_geometry

            positions, report, energies = rdkit_best_conformer_geometry(
                mol,
                num_conformers=count_spin.value(),
                method=method_combo.currentData(),
                max_iterations=iter_spin.value(),
            )
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "コンフォマー生成", str(exc))
            return
        msg = report.message
        if energies:
            msg += f" 最低エネルギー: {min(energies):.4f}"
        self._apply_coordinate_array(mol, positions, "コンフォマー生成", msg)

    def quick_clean_settings_dialog(self) -> None:
        mol = self._require_editable_molecule("クイッククリーニング設定", require_edit_mode=False)
        if mol is None:
            return
        if len(mol.atoms) < 2:
            self.statusBar().showMessage("クイッククリーニング: 原子が1個以下のため処理をスキップしました", 3000)
            return
        dialog = QtWidgets.QDialog(self)
        apply_app_icon(dialog)
        dialog.setWindowTitle("クイッククリーニング設定")
        layout = QtWidgets.QFormLayout(dialog)
        scope_combo = QtWidgets.QComboBox(dialog)
        scope_combo.addItem("全分子", "all")
        scope_combo.addItem("選択原子周辺だけ動かす", "local_neighborhood")
        scope_combo.addItem("選択原子のみ動かす", "selected_only")
        scope_combo.addItem("選択原子を固定", "fix_selected")
        strength_combo = QtWidgets.QComboBox(dialog)
        strength_combo.addItem("弱い", "weak")
        strength_combo.addItem("標準", "normal")
        strength_combo.addItem("強い", "strong")
        strength_combo.setCurrentIndex(1)
        refinement_combo = QtWidgets.QComboBox(dialog)
        refinement_combo.addItem("内蔵のみ", "none")
        refinement_combo.addItem("内蔵 → RDKit UFF", "uff")
        refinement_combo.addItem("内蔵 → RDKit MMFF94", "mmff")
        preferred_refinement = str(
            getattr(getattr(getattr(self, "preferences", None), "builder", None), "quick_clean_refinement", "uff") or "uff"
        ).strip().lower()
        preferred_data = "none" if preferred_refinement == "builtin" else preferred_refinement
        preferred_index = refinement_combo.findData(preferred_data)
        refinement_combo.setCurrentIndex(preferred_index if preferred_index >= 0 else 1)
        local_shells = QtWidgets.QSpinBox(dialog)
        local_shells.setRange(0, 8)
        local_shells.setValue(1)
        local_shells.setToolTip("選択原子から何結合先までを局所クリーンの可動領域に含めるかを指定します。")
        disable_wheel(local_shells)
        internal_iter = QtWidgets.QSpinBox(dialog)
        internal_iter.setRange(10, 5000)
        internal_iter.setValue(220)
        disable_wheel(internal_iter)
        rdkit_iter = QtWidgets.QSpinBox(dialog)
        rdkit_iter.setRange(10, 5000)
        rdkit_iter.setValue(500)
        disable_wheel(rdkit_iter)
        layout.addRow("対象", scope_combo)
        layout.addRow("局所範囲", local_shells)
        layout.addRow("強さ", strength_combo)
        layout.addRow("追加最適化", refinement_combo)
        layout.addRow("内蔵反復数", internal_iter)
        layout.addRow("RDKit反復数", rdkit_iter)
        layout.addRow(QtWidgets.QLabel("価数チェックは行わず、現在の原子・結合・座標だけを最適化します。固定原子は保持されます。"))
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setText("実行")
        buttons.button(QtWidgets.QDialogButtonBox.Cancel).setText("キャンセル")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return

        selected = valid_atom_indices(mol, self.view.selected_atoms)
        scope = str(scope_combo.currentData())
        fixed_indices: set[int] = set()
        mobile_indices: Optional[set[int]] = None
        if scope == "local_neighborhood":
            if not selected:
                QtWidgets.QMessageBox.information(self, "クイッククリーニング設定", "選択原子周辺だけ動かすには原子を選択してください。")
                return
        elif scope == "selected_only":
            if not selected:
                QtWidgets.QMessageBox.information(self, "クイッククリーニング設定", "選択原子のみ動かすには原子を選択してください。")
                return
            mobile_indices = set(selected)
            fixed_indices = set(range(len(mol.atoms))) - mobile_indices
        elif scope == "fix_selected":
            if not selected:
                QtWidgets.QMessageBox.information(self, "クイッククリーニング設定", "選択原子を固定するには原子を選択してください。")
                return
            fixed_indices = set(selected)

        original = self._snapshot(mol)
        original_positions = [atom.pos() for atom in mol.atoms]
        final_positions = None
        rdkit_note = ""
        refinement = str(refinement_combo.currentData())
        try:
            if scope == "local_neighborhood":
                from molecule_editor.core.geometry_cleaner import local_quick_clean_geometry

                method = "internal" if refinement == "none" else f"internal+{refinement}"
                final_positions, quick_report, local_plan = local_quick_clean_geometry(
                    mol,
                    selected,
                    bond_shells=local_shells.value(),
                    method=method,
                    max_iterations=internal_iter.value(),
                    rdkit_iterations=rdkit_iter.value(),
                    strength=strength_combo.currentData(),
                    fixed_atom_indices=fixed_indices,
                )
                rdkit_note = f"; 局所 {len(local_plan.mobile_atom_indices)} atoms"
                if refinement == "uff":
                    rdkit_note += " → RDKit UFF"
                elif refinement == "mmff":
                    rdkit_note += " → RDKit MMFF94"
            else:
                from molecule_editor.core.geometry_cleaner import quick_clean_geometry

                quick_positions, quick_report = quick_clean_geometry(
                    mol,
                    max_iterations=internal_iter.value(),
                    strength=strength_combo.currentData(),
                    fixed_atom_indices=fixed_indices,
                    mobile_atom_indices=mobile_indices,
                )
                if quick_positions.shape != (len(mol.atoms), 3) or not quick_report.success:
                    raise ValueError(quick_report.message or "内蔵クイッククリーニングが収束しませんでした。")
                final_positions = quick_positions
                for atom, pos in zip(mol.atoms, quick_positions):
                    atom.set_pos(pos)
                if refinement == "uff":
                    from molecule_editor.core.geometry_cleaner import quick_clean_geometry_rdkit_uff

                    final_positions, rdkit_report = quick_clean_geometry_rdkit_uff(
                        mol,
                        max_iterations=rdkit_iter.value(),
                        fixed_atom_indices=fixed_indices,
                    )
                    rdkit_note = " → RDKit UFF"
                    if not rdkit_report.success:
                        rdkit_note += "（未収束）"
                elif refinement == "mmff":
                    from molecule_editor.core.geometry_cleaner import quick_clean_geometry_rdkit_mmff

                    final_positions, rdkit_report = quick_clean_geometry_rdkit_mmff(
                        mol,
                        max_iterations=rdkit_iter.value(),
                        fixed_atom_indices=fixed_indices,
                    )
                    rdkit_note = " → RDKit MMFF94"
                    if not rdkit_report.success:
                        rdkit_note += "（未収束）"
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "クイッククリーニング設定", f"クイッククリーニングに失敗しました。座標は変更しません。\n\n{exc}")
            return
        finally:
            for atom, pos in zip(mol.atoms, original_positions):
                atom.set_pos(pos)

        if final_positions is None:
            self.statusBar().showMessage("クイッククリーニング設定: 変更はありません", 4000)
            return
        try:
            import numpy as _np
            arr = _np.asarray(final_positions, dtype=float)
            old = _np.asarray(original_positions, dtype=float)
            max_disp = float(_np.max(_np.linalg.norm(arr - old, axis=1))) if arr.size else 0.0
        except Exception:
            max_disp = 0.0
        if max_disp < 1.0e-6:
            self.statusBar().showMessage("クイッククリーニング設定: 変更はありません", 4000)
            return
        self._push_specific_undo_snapshot(mol, original)
        for atom, pos in zip(mol.atoms, final_positions):
            atom.set_pos(pos)
        mol.modified = True
        self.view.update_geometry_after_edit()
        self._refresh_side_texts()
        self._update_tree_for_molecule(mol)
        self.statusBar().showMessage(
            f"クイッククリーニング完了: 内蔵 {quick_report.iterations} step{rdkit_note}; 最大移動 {max_disp:.3f} Å",
            7000,
        )

    def _get_volume_manager_model(self):  # noqa: ANN202
        if self._volume_manager_model is None:
            from molecule_editor.gui.volume_manager import VolumeManagerModel

            self._volume_manager_model = VolumeManagerModel()
        return self._volume_manager_model

    def _register_current_cube_in_volume_manager(self, note: str = "") -> None:
        mol = self.view.molecule
        if mol is None or mol.cube is None:
            return
        try:
            self._get_volume_manager_model().register_current_cube(mol, mol.cube, note=note)
        except Exception:
            # Volume manager is a convenience cache; display must not fail if a
            # duplicate or malformed grid cannot be cached.
            pass

    def show_volume_manager_window(self) -> None:
        mol = self.view.molecule
        if mol is None:
            QtWidgets.QMessageBox.information(self, "ボリューム／グリッド管理", "先に分子を読み込んで選択してください。")
            return
        from molecule_editor.gui.busy_context import busy_status

        with busy_status(self, "ボリューム／グリッド管理を読み込み中..."):
            from molecule_editor.gui.volume_manager import VolumeManagerDialog

        if mol.cube is not None:
            self._register_current_cube_in_volume_manager(note="current display cube")
        dialog = self._volume_manager_dialog
        if dialog is not None and dialog.isVisible():
            dialog.refresh()
            dialog.raise_()
            dialog.activateWindow()
            return
        dialog = VolumeManagerDialog(mol, self._get_volume_manager_model(), self)
        self._volume_manager_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def show_volume_slice_window(self) -> None:
        mol = self.view.molecule
        if mol is None or mol.cube is None:
            QtWidgets.QMessageBox.information(self, "ボリュームスライス／等高線", "先にCube/軌道/密度を表示してください。")
            return
        from molecule_editor.gui.busy_context import busy_status

        with busy_status(self, "Slice/Contour UIを読み込み中..."):
            from molecule_editor.gui.volume_slice_dialog import VolumeSliceDialog

        dialog = VolumeSliceDialog(parent=self)
        dialog.exec()

    def show_surface_map_window(self) -> None:
        MainWindowSurfaceMapMixin.show_surface_map_window(self)

    def show_job_dashboard_window(self) -> None:
        from molecule_editor.gui.busy_context import busy_status

        with busy_status(self, "ジョブダッシュボードを読み込み中..."):
            from molecule_editor.gui.job_dashboard import RemoteJobDashboardDialog
            from molecule_editor.gui.job_dashboard_model import JobDashboardModel
            from molecule_editor.core.remote_profiles import default_remote_profile

        dialog = getattr(self, "_job_dashboard_dialog", None)
        if dialog is not None and dialog.isVisible():
            dialog.raise_()
            dialog.activateWindow()
            return
        dialog = RemoteJobDashboardDialog(model=JobDashboardModel.from_store(), profiles=[default_remote_profile()], parent=self)
        dialog.resultFilesReady.connect(self.open_paths)
        self._job_dashboard_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def show_result_dashboard_window(self) -> None:
        mol = self.view.molecule
        if mol is None:
            QtWidgets.QMessageBox.information(self, "統合結果ダッシュボード", "先に計算結果または分子を読み込んで選択してください。")
            return
        from molecule_editor.gui.busy_context import busy_status

        with busy_status(self, "結果ダッシュボードを読み込み中..."):
            from molecule_editor.gui.result_dashboard import ResultDashboardDialog, result_dashboard_model_from_molecule

        if ResultDashboardDialog is None:
            QtWidgets.QMessageBox.warning(self, "統合結果ダッシュボード", "PySide6 が利用できないためダッシュボードを表示できません。")
            return
        dialog = getattr(self, "_result_dashboard_dialog", None)
        if dialog is not None and dialog.isVisible() and getattr(dialog, "molecule", None) is mol:
            dialog.raise_()
            dialog.activateWindow()
            return
        dialog = ResultDashboardDialog(result_dashboard_model_from_molecule(mol), self)
        dialog.molecule = mol
        self._result_dashboard_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def show_trajectory_viewer_window(self) -> None:
        mol = self.view.molecule
        if mol is None:
            QtWidgets.QMessageBox.information(self, "トラジェクトリビューア", "先にtrajectoryまたは計算結果を読み込んで選択してください。")
            return
        from molecule_editor.gui.busy_context import busy_status

        with busy_status(self, "トラジェクトリビューアを読み込み中..."):
            from molecule_editor.gui.trajectory_viewer import TrajectoryPlaybackModel, TrajectoryViewerDialog

        if TrajectoryViewerDialog is None:
            QtWidgets.QMessageBox.warning(self, "トラジェクトリビューア", "PySide6 が利用できないためトラジェクトリビューアを表示できません。")
            return
        model = TrajectoryPlaybackModel.from_molecules(self.molecules, mol)
        if not model.has_trajectory:
            QtWidgets.QMessageBox.information(self, "トラジェクトリビューア", "この項目には複数フレームのtrajectoryが見つかりません。")
            return
        dialog = getattr(self, "_trajectory_viewer_dialog", None)
        if dialog is not None and dialog.isVisible() and getattr(dialog, "source_path", None) == model.source_path:
            dialog.raise_()
            dialog.activateWindow()
            return
        dialog = TrajectoryViewerDialog(model, self)
        dialog.source_path = model.source_path
        dialog.frameRequested.connect(self._display_trajectory_frame_from_viewer)
        if hasattr(dialog, "editableFrameRequested"):
            dialog.editableFrameRequested.connect(self._add_trajectory_editable_copy_from_viewer)
        self._trajectory_viewer_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _display_trajectory_frame_from_viewer(self, frame_molecule: object) -> None:
        if not isinstance(frame_molecule, Molecule):
            return
        self._display_molecule_from_tree(frame_molecule, reset_camera=False)
        self._refresh_side_texts(update_coordinate=True)
        self._sync_energy_plot_selection(frame_molecule)
        try:
            self.statusBar().showMessage(f"トラジェクトリのフレーム {frame_molecule.metadata.get('trajectory_frame_index') or frame_molecule.metadata.get('frame_index') or ''} を表示しました", 1500)
        except Exception:
            pass

    def _add_trajectory_editable_copy_from_viewer(self, clone: object) -> None:
        if not isinstance(clone, Molecule):
            return
        self._add_molecule(clone, activate=True)
        try:
            self.statusBar().showMessage("選択フレームから構造編集用コピーを作成しました", 4000)
        except Exception:
            pass

    def show_calculation_setup_window(self) -> None:
        mol = self.view.molecule
        if mol is None:
            QtWidgets.QMessageBox.information(self, "計算をセットアップ", "先に分子を読み込んで選択してください。")
            return

        from molecule_editor.core.calculation_input_import import calculation_input_import_from_molecule

        imported = calculation_input_import_from_molecule(mol)
        dialog = self._calculation_setup_dialog
        if dialog is not None and dialog.isVisible():
            dialog.set_molecule(mol)
            dialog.apply_calculation_import(imported)
            dialog.raise_()
            dialog.activateWindow()
            return

        from molecule_editor.gui.busy_context import busy_status

        with busy_status(self, "計算セットアップUIを読み込み中..."):
            from molecule_editor.gui.calculation_setup_dialog import CalculationSetupDialog

            dialog = CalculationSetupDialog(mol, self)
        dialog.apply_calculation_import(imported)
        dialog.resultFilesReady.connect(self.open_paths)
        dialog.finished.connect(lambda _result: self._clear_calculation_setup_dialog(dialog))
        self._calculation_setup_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _clear_calculation_setup_dialog(self, dialog: CalculationSetupDialog) -> None:
        if self._calculation_setup_dialog is dialog:
            self._calculation_setup_dialog = None

    # ------------------------------------------------------------------
    # Edit actions / undo
    # ------------------------------------------------------------------
    def _snapshot(self, mol: Molecule) -> Snapshot:
        return make_snapshot(mol, include_annotations=True)

    def _restore_snapshot_data(self, mol: Molecule, snap: Snapshot, mark_modified: bool = True) -> None:
        """Restore molecule data without rendering.

        Live slider previews call this for every value. Rendering the original
        structure before rendering the preview structure causes visible
        flicker/vibration, so scene updates are performed separately.
        """
        restore_snapshot_data(mol, snap, mark_modified=mark_modified)

    def _restore_snapshot(self, mol: Molecule, snap: Snapshot, mark_modified: bool = True) -> None:
        self._restore_snapshot_data(mol, snap, mark_modified=mark_modified)
        self.view.normalize_selection(emit=False)
        self.view.refresh_scene(reset_camera=False)
        self.view.normalize_selection(emit=False)
        self.view.selection_changed.emit()
        self._refresh_side_texts()
        self._update_tree_for_molecule(mol)
        self._update_actions_enabled()

    def _push_undo_snapshot(self) -> None:
        mol = self.view.molecule
        if mol is None:
            return
        self._edit_history.push_undo(mol, self._snapshot(mol))
        self._update_actions_enabled()

    def _show_property_edit_warning(self, title: str, message: object) -> None:
        from molecule_editor.gui.message_boxes import safe_warning

        safe_warning(self, title, message)

    def _bond_index_for_atoms(self, mol: Molecule, i: int, j: int) -> int | None:
        a, b = sorted((int(i), int(j)))
        for idx, bond in enumerate(mol.bonds):
            if sorted((int(bond.i), int(bond.j))) == [a, b]:
                return idx
        return None

    def _selected_atom_index_for_properties(self) -> int | None:
        mol = self.view.molecule
        if mol is None:
            return None
        selected = valid_atom_indices(mol, getattr(self.view, "selected_atoms", []))
        if len(selected) != 1:
            self._show_property_edit_warning("原子プロパティ", "原子を1つ選択してください。")
            return None
        return int(selected[0])

    def _selected_bond_index_for_properties(self) -> int | None:
        mol = self.view.molecule
        if mol is None:
            return None
        selected = valid_atom_indices(mol, getattr(self.view, "selected_atoms", []))
        if len(selected) < 2:
            self._show_property_edit_warning("結合プロパティ", "結合両端の原子を2つ選択してください。")
            return None
        i, j = int(selected[-2]), int(selected[-1])
        idx = self._bond_index_for_atoms(mol, i, j)
        if idx is None:
            self._show_property_edit_warning("結合プロパティ", "選択した2原子間に結合がありません。")
            return None
        return int(idx)

    def apply_atom_property_model(self, model) -> bool:  # noqa: ANN001
        from molecule_editor.core.property_editors import commit_atom_property_model

        mol = self.view.molecule
        if mol is None:
            return False
        try:
            require_geometry_editable(mol, "原子プロパティ")
        except DocumentEditError:
            self._show_property_edit_warning("原子プロパティ", "この文書は直接編集できません。編集用コピーを作成してから変更してください。")
            return False
        before = self._snapshot(mol)
        try:
            warnings = commit_atom_property_model(mol, model)
        except Exception as exc:
            self._show_property_edit_warning("原子プロパティ", str(exc))
            return False
        if not current_differs_from_snapshot(mol, before):
            self.statusBar().showMessage("原子プロパティは変更されませんでした", 2500)
            return False
        self._push_specific_undo_snapshot(mol, before)
        self.view.update_geometry_after_edit()
        self.view.normalize_selection(emit=False)
        self._refresh_side_texts()
        self._update_tree_for_molecule(mol)
        self.statusBar().showMessage("原子プロパティを更新しました", 3000)
        if warnings:
            self._show_property_edit_warning("原子プロパティ", "\n".join(warnings))
        return True

    def apply_bond_property_model(self, model) -> bool:  # noqa: ANN001
        from molecule_editor.core.property_editors import commit_bond_property_model

        mol = self.view.molecule
        if mol is None:
            return False
        try:
            require_geometry_editable(mol, "結合プロパティ")
        except DocumentEditError:
            self._show_property_edit_warning("結合プロパティ", "この文書は直接編集できません。編集用コピーを作成してから変更してください。")
            return False
        before = self._snapshot(mol)
        try:
            warnings = commit_bond_property_model(mol, model)
        except Exception as exc:
            self._show_property_edit_warning("結合プロパティ", str(exc))
            return False
        if not current_differs_from_snapshot(mol, before):
            self.statusBar().showMessage("結合プロパティは変更されませんでした", 2500)
            return False
        self._push_specific_undo_snapshot(mol, before)
        self.view.update_geometry_after_edit()
        self.view.normalize_selection(emit=False)
        self._refresh_side_texts()
        self._update_tree_for_molecule(mol)
        self.statusBar().showMessage("結合プロパティを更新しました", 3000)
        if warnings:
            self._show_property_edit_warning("結合プロパティ", "\n".join(warnings))
        return True

    def edit_selected_atom_properties(self) -> bool:
        mol = self.view.molecule
        if mol is None:
            return False
        atom_index = self._selected_atom_index_for_properties()
        if atom_index is None:
            return False
        try:
            require_geometry_editable(mol, "原子プロパティ")
        except DocumentEditError:
            self._show_property_edit_warning("原子プロパティ", "この文書は直接編集できません。編集用コピーを作成してから変更してください。")
            return False
        from molecule_editor.gui.atom_property_editor import AtomPropertyDialog

        dialog = AtomPropertyDialog(mol, atom_index, self)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return False
        return self.apply_atom_property_model(dialog.to_model())

    def edit_selected_bond_properties(self) -> bool:
        mol = self.view.molecule
        if mol is None:
            return False
        bond_index = self._selected_bond_index_for_properties()
        if bond_index is None:
            return False
        try:
            require_geometry_editable(mol, "結合プロパティ")
        except DocumentEditError:
            self._show_property_edit_warning("結合プロパティ", "この文書は直接編集できません。編集用コピーを作成してから変更してください。")
            return False
        from molecule_editor.gui.bond_property_editor import BondPropertyDialog

        dialog = BondPropertyDialog(mol, bond_index, self)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return False
        return self.apply_bond_property_model(dialog.to_model())

    def undo(self) -> None:
        mol = self.view.molecule
        if mol is None or self._step_crystal_figure_history(redo=False):
            return
        previous = self._edit_history.pop_undo(mol)
        if previous is None:
            return
        self._edit_history.push_redo(mol, self._snapshot(mol))
        self._restore_snapshot(mol, previous)
        self.statusBar().showMessage("元に戻しました", 3000)

    def redo(self) -> None:
        mol = self.view.molecule
        if mol is None or self._step_crystal_figure_history(redo=True):
            return
        next_snapshot = self._edit_history.pop_redo(mol)
        if next_snapshot is None:
            return
        self._edit_history.push_undo(mol, self._snapshot(mol))
        self._restore_snapshot(mol, next_snapshot)
        self.statusBar().showMessage("やり直しました", 3000)

    def delete_selected_atoms(self) -> None:
        if not self._require_build_mode():
            return
        self._delete_atom_indices(list(self.view.selected_atoms), "原子削除")

    def change_selected_bond_order(self) -> None:
        if not self._require_edit_mode():
            return
        self._show_bond_edit_dialog()

    def infer_bond_orders_current_molecule(self, *, confirm: bool = True) -> None:
        """Reinfer bond orders for the currently displayed editable molecule.

        This is an explicit user action.  Unlike load-time inference, it may
        overwrite existing/manual bond orders, so it is gated by edit mode, asks
        for confirmation in interactive sessions, and records an undo snapshot
        before applying changes.
        """
        mol = self._require_editable_molecule("結合次数を自動判定")
        if mol is None:
            return
        if not getattr(mol, "bonds", None):
            self.statusBar().showMessage("結合次数を自動判定: 結合がありません", 3000)
            return

        if confirm:
            from molecule_editor.gui.message_boxes import modal_dialogs_suppressed

            proceed = bool(modal_dialogs_suppressed())
            if not proceed:
                answer = QtWidgets.QMessageBox.question(
                    self,
                    "結合次数を自動判定",
                    "現在の結合次数を距離と原子価制約から再推定します。\n"
                    "手動で設定した結合次数が上書きされる可能性があります。\n\n"
                    "実行しますか？",
                    QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
                    QtWidgets.QMessageBox.StandardButton.No,
                )
                proceed = answer == QtWidgets.QMessageBox.StandardButton.Yes
            if not proceed:
                return

        from molecule_editor.core.bond_order_inference import infer_bond_orders

        preview_report = infer_bond_orders(mol, apply=False, preserve_explicit=False)
        if int(preview_report.changed_count) <= 0:
            # Store the diagnostics without marking the molecule as edited so a
            # user can still inspect metadata/report state after a no-op run.
            from molecule_editor.core.bond_order_inference import store_bond_order_inference_report

            store_bond_order_inference_report(mol, preview_report)
            self.statusBar().showMessage(
                f"結合次数を自動判定: 変更はありません（候補 {preview_report.total_count} 件）",
                4000,
            )
            self._refresh_side_texts()
            return

        original = self._snapshot(mol)
        report = infer_bond_orders(mol, apply=True, preserve_explicit=False)
        if not current_differs_from_snapshot(mol, original):
            self.statusBar().showMessage("結合次数を自動判定: 変更はありません", 3000)
            self._refresh_side_texts()
            return

        self._push_specific_undo_snapshot(mol, original)
        mol.modified = True
        self.view.refresh_scene(reset_camera=False)
        self.view.normalize_selection(emit=False)
        self._refresh_side_texts()
        self._update_tree_for_molecule(mol)
        self._update_actions_enabled()
        warnings = len(getattr(report, "warnings", ()) or ())
        suffix = f"; 警告 {warnings} 件" if warnings else ""
        self.statusBar().showMessage(
            f"結合次数を自動判定: {report.changed_count} 件を更新しました{suffix}",
            5000,
        )

    def change_distance_dialog(self) -> None:
        if not self._require_edit_mode():
            return
        self._set_measurement_value_dialog("distance")

    def change_angle_dialog(self) -> None:
        if not self._require_edit_mode():
            return
        self._set_measurement_value_dialog("angle")

    def change_dihedral_dialog(self) -> None:
        if not self._require_edit_mode():
            return
        self._set_measurement_value_dialog("dihedral")

    def select_component_from_current_selection(self) -> None:
        mol = self.view.molecule
        if mol is None or not self.view.selected_atoms:
            QtWidgets.QMessageBox.information(self, "分子全体を選択", "分子内の原子を1つ以上選択してください。")
            return
        selected = valid_atom_indices(mol, self.view.selected_atoms)
        if not selected:
            return
        if self.view.select_molecule_containing_atom(selected[0]):
            self.statusBar().showMessage("選択原子が属する分子全体を選択しました", 3000)

    def _selected_indices_for_geometry_edit(self, minimum: int, title: str) -> Optional[List[int]]:
        mol = self.view.molecule
        if mol is None:
            return None
        try:
            require_geometry_editable(mol, title)
        except DocumentEditError:
            QtWidgets.QMessageBox.information(self, title, "この文書は直接編集できません。通常分子として抽出してから編集してください。")
            return None
        if not self._require_edit_mode():
            return None
        selected = valid_atom_indices(mol, self.view.selected_atoms)
        if len(selected) < int(minimum):
            QtWidgets.QMessageBox.information(self, title, f"原子を{minimum}つ以上選択してください。")
            return None
        return selected

    def _commit_geometry_command(self, command: "GeometryCommand") -> bool:
        from molecule_editor.builder.commands import execute_geometry_command

        mol = self.view.molecule
        if mol is None:
            return False
        result = execute_geometry_command(mol, command)
        if result.error is not None:
            QtWidgets.QMessageBox.warning(self, command.title, str(result.error))
            return False
        if not result.changed:
            self.statusBar().showMessage("構造は変更されませんでした", 2500)
            return False
        self._push_specific_undo_snapshot(mol, result.before)
        self.view.update_geometry_after_edit()
        self.statusBar().showMessage(f"{command.title}を適用しました", 3000)
        return True

    def _commit_geometry_operation(self, title: str, operation) -> bool:  # noqa: ANN001
        from molecule_editor.builder.commands import GeometryCommand

        return self._commit_geometry_command(GeometryCommand(title=title, operation=operation))

    def translate_selected_atoms(self, dx: float, dy: float, dz: float) -> bool:
        selected = self._selected_indices_for_geometry_edit(1, "選択原子を並進")
        if selected is None:
            return False
        if abs(float(dx)) < 1.0e-12 and abs(float(dy)) < 1.0e-12 and abs(float(dz)) < 1.0e-12:
            self.statusBar().showMessage("並進量が0です", 2500)
            return False

        def op(mol: Molecule) -> bool:
            return bool(translate_atom_indices(mol, selected, (float(dx), float(dy), float(dz))))

        return self._commit_geometry_operation("選択原子の並進", op)

    def rotate_selected_atoms(self, axis, angle_deg_value: float) -> bool:  # noqa: ANN001
        selected = self._selected_indices_for_geometry_edit(1, "選択原子を回転")
        if selected is None:
            return False
        if abs(float(angle_deg_value)) < 1.0e-12:
            self.statusBar().showMessage("回転角が0です", 2500)
            return False

        def op(mol: Molecule) -> bool:
            return bool(rotate_atom_indices(mol, selected, axis=axis, angle_deg_value=float(angle_deg_value)))

        return self._commit_geometry_operation("選択原子の回転", op)

    def rotate_selected_fragment_around_bond(self, angle_deg_value: float, moving_side: str = "j") -> bool:
        selected = self._selected_indices_for_geometry_edit(2, "結合軸まわりに回転")
        if selected is None:
            return False
        if abs(float(angle_deg_value)) < 1.0e-12:
            self.statusBar().showMessage("回転角が0です", 2500)
            return False
        i, j = selected[-2], selected[-1]

        def op(mol: Molecule) -> bool:
            moved = rotate_bond_axis_side(mol, i, j, float(angle_deg_value), moving_side=str(moving_side or "j"))
            return bool(moved)

        return self._commit_geometry_operation("結合軸回転", op)

    def _geometry_spin(self, minimum: float, maximum: float, value: float, decimals: int, suffix: str = "") -> QtWidgets.QDoubleSpinBox:
        spin = QtWidgets.QDoubleSpinBox(self)
        spin.setRange(float(minimum), float(maximum))
        spin.setDecimals(int(decimals))
        spin.setSingleStep(0.1 if suffix.strip() == "Å" else 5.0)
        spin.setValue(float(value))
        spin.setSuffix(suffix)
        disable_wheel(spin)
        spin.installEventFilter(self)
        return spin

    def translate_selected_atoms_dialog(self) -> None:
        if self._selected_indices_for_geometry_edit(1, "選択原子を並進") is None:
            return
        dialog = QtWidgets.QDialog(self)
        apply_app_icon(dialog)
        dialog.setWindowTitle("選択原子を並進")
        layout = QtWidgets.QFormLayout(dialog)
        dx = self._geometry_spin(-1000.0, 1000.0, 0.0, 4, " Å")
        dy = self._geometry_spin(-1000.0, 1000.0, 0.0, 4, " Å")
        dz = self._geometry_spin(-1000.0, 1000.0, 0.0, 4, " Å")
        layout.addRow("Δx", dx)
        layout.addRow("Δy", dy)
        layout.addRow("Δz", dz)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setText("適用")
        buttons.button(QtWidgets.QDialogButtonBox.Cancel).setText("キャンセル")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)
        if dialog.exec() == QtWidgets.QDialog.Accepted:
            self.translate_selected_atoms(dx.value(), dy.value(), dz.value())

    def rotate_selected_atoms_dialog(self) -> None:
        if self._selected_indices_for_geometry_edit(1, "選択原子を回転") is None:
            return
        dialog = QtWidgets.QDialog(self)
        apply_app_icon(dialog)
        dialog.setWindowTitle("選択原子を回転")
        layout = QtWidgets.QFormLayout(dialog)
        axis_combo = QtWidgets.QComboBox(dialog)
        axis_combo.addItem("X軸", (1.0, 0.0, 0.0))
        axis_combo.addItem("Y軸", (0.0, 1.0, 0.0))
        axis_combo.addItem("Z軸", (0.0, 0.0, 1.0))
        angle_spin = self._geometry_spin(-360.0, 360.0, 0.0, 3, " °")
        layout.addRow("回転軸", axis_combo)
        layout.addRow("角度", angle_spin)
        layout.addRow(QtWidgets.QLabel("選択原子群の重心を中心に回転します。"))
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setText("適用")
        buttons.button(QtWidgets.QDialogButtonBox.Cancel).setText("キャンセル")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)
        if dialog.exec() == QtWidgets.QDialog.Accepted:
            self.rotate_selected_atoms(axis_combo.currentData(), angle_spin.value())

    def rotate_selected_fragment_around_bond_dialog(self) -> None:
        if self._selected_indices_for_geometry_edit(2, "結合軸まわりに回転") is None:
            return
        dialog = QtWidgets.QDialog(self)
        apply_app_icon(dialog)
        dialog.setWindowTitle("結合軸まわりに回転")
        layout = QtWidgets.QFormLayout(dialog)
        side_combo = QtWidgets.QComboBox(dialog)
        side_combo.addItem("最後の2原子の第2側を回転", "j")
        side_combo.addItem("最後の2原子の第1側を回転", "i")
        angle_spin = self._geometry_spin(-360.0, 360.0, 0.0, 3, " °")
        layout.addRow("回転する側", side_combo)
        layout.addRow("角度", angle_spin)
        layout.addRow(QtWidgets.QLabel("最後に選択した2原子を結合軸として、片側フラグメントを回転します。"))
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setText("適用")
        buttons.button(QtWidgets.QDialogButtonBox.Cancel).setText("キャンセル")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)
        if dialog.exec() == QtWidgets.QDialog.Accepted:
            self.rotate_selected_fragment_around_bond(angle_spin.value(), side_combo.currentData())

    def _push_specific_undo_snapshot(self, mol: Molecule, snapshot: Snapshot) -> None:
        self._edit_history.push_undo(mol, snapshot)
        self._update_actions_enabled()

    def _set_bond_order_no_undo(self, mol: Molecule, i: int, j: int, order: int) -> None:
        a, b = min(i, j), max(i, j)
        order = normalize_bond_order(order)
        for bond in mol.bonds:
            if (bond.i, bond.j) == (a, b):
                bond.order = order
                return
        mol.bonds.append(Bond(a, b, order))

    def _current_bond_order(self, mol: Molecule, i: int, j: int) -> int:
        a, b = min(i, j), max(i, j)
        for bond in mol.bonds:
            if (bond.i, bond.j) == (a, b):
                return normalize_bond_order(bond.order)
        return 1

    def _selected_indices_or_warn(self, required: int, title: str) -> Optional[List[int]]:
        mol = self.view.molecule
        if mol is None or len(self.view.selected_atoms) < required:
            QtWidgets.QMessageBox.information(self, title, f"原子を{required}つ以上選択してください。")
            return None
        return list(self.view.selected_atoms[-required:])

    def _live_edit_dialog(self, title: str, value_label: str, initial: float, minimum: float, maximum: float, decimals: int, apply_value, slider_factor: float, extra_widgets: Optional[List[tuple[str, QtWidgets.QWidget]]] = None) -> None:
        mol = self.view.molecule
        if mol is None:
            return
        original = self._snapshot(mol)
        dialog = QtWidgets.QDialog(self)
        apply_app_icon(dialog)
        dialog.setWindowTitle(title)
        layout = QtWidgets.QFormLayout(dialog)
        if extra_widgets:
            for label, widget in extra_widgets:
                layout.addRow(label, widget)
        spin = QtWidgets.QDoubleSpinBox()
        spin.setRange(minimum, maximum)
        spin.setDecimals(decimals)
        spin.setSingleStep(10.0 ** (-max(decimals, 0)) if decimals > 0 else 1.0)
        spin.setKeyboardTracking(False)
        spin.setValue(initial)
        value_control = NumericSpinSlider(
            spinbox=spin,
            slider_min=float(minimum),
            slider_max=float(maximum),
            slider_factor=float(slider_factor),
            disable_mouse_wheel=True,
            parent=dialog,
        )
        spin.installEventFilter(self)
        value_control.slider.installEventFilter(self)
        layout.addRow(value_label, value_control)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setText("決定")
        buttons.button(QtWidgets.QDialogButtonBox.Cancel).setText("キャンセル")
        layout.addRow(buttons)
        last_preview_value = {"value": None}
        pending_preview_value = {"value": None}
        preview_timer = QtCore.QTimer(dialog)
        preview_timer.setSingleShot(True)
        preview_timer.setInterval(16)
        previous_active_spin = self._active_live_spin
        previous_active_molecule = self._active_live_molecule
        previous_active_snapshot = self._active_live_original_snapshot
        self._active_live_spin = spin
        self._active_live_molecule = mol
        self._active_live_original_snapshot = original

        def apply_pending_live_preview(*, forced: bool = False) -> None:
            # Always rebuild the preview from the dialog-open snapshot. This avoids
            # cumulative drift.  Use data-only restore so the original structure is
            # not rendered between slider positions.  The QTimer coalesces slider
            # bursts to at most one preview per event-loop tick.
            value = pending_preview_value["value"]
            if value is None:
                return
            numeric_value = float(value)
            pending_preview_value["value"] = None
            if last_preview_value["value"] == numeric_value and not forced:
                return
            last_preview_value["value"] = numeric_value
            with perf_span("gui.live_edit.preview_apply", title=title, forced=forced):
                self._restore_snapshot_data(mol, original, mark_modified=False)
                apply_value(numeric_value)
                self.view.preview_geometry_after_edit()

        def queue_live_preview(value: float) -> None:
            numeric_value = float(value)
            if pending_preview_value["value"] == numeric_value:
                return
            pending_preview_value["value"] = numeric_value
            perf_event("gui.live_edit.preview_queued", title=title, timer_active=preview_timer.isActive())
            if not preview_timer.isActive():
                preview_timer.start()

        def flush_live_preview_before_accept() -> None:
            if preview_timer.isActive():
                preview_timer.stop()
            with perf_span("gui.live_edit.preview_flush", title=title):
                apply_pending_live_preview(forced=True)
            dialog.accept()

        preview_timer.timeout.connect(lambda: apply_pending_live_preview(forced=False))
        value_control.valueChanged.connect(queue_live_preview)
        buttons.accepted.connect(flush_live_preview_before_accept)
        buttons.rejected.connect(dialog.reject)
        result = dialog.exec()
        if preview_timer.isActive():
            preview_timer.stop()
        self._active_live_spin = previous_active_spin
        self._active_live_molecule = previous_active_molecule
        self._active_live_original_snapshot = previous_active_snapshot
        if result == QtWidgets.QDialog.Accepted:
            if current_differs_from_snapshot(mol, original):
                self._push_specific_undo_snapshot(mol, original)
                mol.modified = True
                self._on_molecule_modified()
        else:
            self._restore_snapshot(mol, original, mark_modified=False)
            self.statusBar().showMessage("変更をキャンセルしました", 3000)

    def _restore_active_live_original(self, render: bool = False) -> None:
        if self._active_live_molecule is None or self._active_live_original_snapshot is None:
            return
        if render:
            self._restore_snapshot(self._active_live_molecule, self._active_live_original_snapshot, mark_modified=False)
        else:
            self._restore_snapshot_data(self._active_live_molecule, self._active_live_original_snapshot, mark_modified=False)

    def _make_fragment_checkbox(self) -> QtWidgets.QCheckBox:
        checkbox = QtWidgets.QCheckBox("選択原子に結合した構造も一緒に動かす")
        checkbox.setToolTip("ONにすると、対象結合を一時的に切ったときに同じ側へ属する原子群をまとめて動かします。環状構造など分離できない場合は選択原子のみを動かします。")
        return checkbox

    def _show_bond_edit_dialog(self) -> None:
        indices = self._selected_indices_or_warn(2, "結合を変更")
        if indices is None:
            return
        mol = self.view.molecule
        if mol is None:
            return
        i, j = indices
        if i == j:
            return
        current_order = self._current_bond_order(mol, i, j)
        current_distance = distance(mol.atoms[i], mol.atoms[j])

        order_combo = QtWidgets.QComboBox()
        order_combo.addItems(["単結合", "二重結合", "三重結合", "1.5重結合（芳香族）"])
        order_combo.setCurrentIndex(current_order - 1)

        move_combo = QtWidgets.QComboBox()
        move_combo.addItem("第1原子を動かす", "first")
        move_combo.addItem("第2原子を動かす", "last")
        move_combo.addItem("両方を動かす", "both")
        move_combo.setCurrentIndex(1)

        fragment_checkbox = self._make_fragment_checkbox()

        def apply_distance_and_order(value: float) -> None:
            self._set_bond_order_no_undo(mol, i, j, order_combo.currentIndex() + 1)
            set_distance_ex(
                mol,
                i,
                j,
                value,
                move_mode=move_combo.currentData(),
                include_fragment=fragment_checkbox.isChecked(),
            )

        def reapply_current() -> None:
            if self._active_live_spin is not None:
                self._restore_active_live_original(render=False)
                apply_distance_and_order(float(self._active_live_spin.value()))
                self.view.preview_geometry_after_edit()

        order_combo.currentIndexChanged.connect(lambda _idx: reapply_current())
        move_combo.currentIndexChanged.connect(lambda _idx: reapply_current())
        fragment_checkbox.toggled.connect(lambda _checked: reapply_current())

        self._live_edit_dialog(
            "結合を変更",
            "結合長 / Å",
            current_distance,
            0.0,
            max(5.0, current_distance * 3.0),
            4,
            apply_distance_and_order,
            1000.0,
            extra_widgets=[
                ("結合の種類", order_combo),
                ("移動する原子", move_combo),
                ("フラグメント移動", fragment_checkbox),
            ],
        )

    def _set_measurement_value_dialog(self, kind: str) -> None:
        mol = self.view.molecule
        if mol is None:
            return
        if kind == "distance":
            indices = self._selected_indices_or_warn(2, "結合長を変更")
            if indices is None:
                return
            i, j = indices
            current = distance(mol.atoms[i], mol.atoms[j])
            move_combo = QtWidgets.QComboBox()
            move_combo.addItem("第1原子を動かす", "first")
            move_combo.addItem("第2原子を動かす", "last")
            move_combo.addItem("両方を動かす", "both")
            move_combo.setCurrentIndex(1)
            fragment_checkbox = self._make_fragment_checkbox()
            def apply_value(value: float) -> None:
                set_distance_ex(mol, i, j, value, move_mode=move_combo.currentData(), include_fragment=fragment_checkbox.isChecked())
            def reapply_current() -> None:
                if self._active_live_spin is not None:
                    self._restore_active_live_original(render=False)
                    apply_value(float(self._active_live_spin.value()))
                    self.view.preview_geometry_after_edit()
            move_combo.currentIndexChanged.connect(lambda _idx: reapply_current())
            fragment_checkbox.toggled.connect(lambda _checked: reapply_current())
            self._live_edit_dialog(
                "結合長を変更",
                "距離 / Å",
                current,
                0.0,
                max(5.0, current * 3.0),
                4,
                apply_value,
                1000.0,
                extra_widgets=[("移動する原子", move_combo), ("フラグメント移動", fragment_checkbox)],
            )
        elif kind == "angle":
            indices = self._selected_indices_or_warn(3, "結合角を変更")
            if indices is None:
                return
            i, j, k = indices
            current = angle_deg(mol.atoms[i], mol.atoms[j], mol.atoms[k])
            move_combo = QtWidgets.QComboBox()
            move_combo.addItem("第1原子を動かす", "first")
            move_combo.addItem("第2原子を動かす（頂点）", "middle")
            move_combo.addItem("第3原子を動かす", "last")
            move_combo.setCurrentIndex(2)
            fragment_checkbox = self._make_fragment_checkbox()
            def apply_value(value: float) -> None:
                set_angle_ex(mol, i, j, k, value, move_mode=move_combo.currentData(), include_fragment=fragment_checkbox.isChecked())
            def reapply_current() -> None:
                if self._active_live_spin is not None:
                    self._restore_active_live_original(render=False)
                    apply_value(float(self._active_live_spin.value()))
                    self.view.preview_geometry_after_edit()
            move_combo.currentIndexChanged.connect(lambda _idx: reapply_current())
            fragment_checkbox.toggled.connect(lambda _checked: reapply_current())
            self._live_edit_dialog(
                "結合角を変更",
                "角度 / °",
                current,
                0.0,
                180.0,
                3,
                apply_value,
                10.0,
                extra_widgets=[("移動する原子", move_combo), ("フラグメント移動", fragment_checkbox)],
            )
        else:
            indices = self._selected_indices_or_warn(4, "二面角を変更")
            if indices is None:
                return
            i, j, k, l = indices
            current = dihedral_deg(mol.atoms[i], mol.atoms[j], mol.atoms[k], mol.atoms[l])
            move_combo = QtWidgets.QComboBox()
            move_combo.addItem("第1原子を動かす", "first")
            move_combo.addItem("第4原子を動かす", "last")
            move_combo.setCurrentIndex(1)
            fragment_checkbox = self._make_fragment_checkbox()
            def apply_value(value: float) -> None:
                set_dihedral_ex(mol, i, j, k, l, value, move_mode=move_combo.currentData(), include_fragment=fragment_checkbox.isChecked())
            def reapply_current() -> None:
                if self._active_live_spin is not None:
                    self._restore_active_live_original(render=False)
                    apply_value(float(self._active_live_spin.value()))
                    self.view.preview_geometry_after_edit()
            move_combo.currentIndexChanged.connect(lambda _idx: reapply_current())
            fragment_checkbox.toggled.connect(lambda _checked: reapply_current())
            self._live_edit_dialog(
                "二面角を変更",
                "二面角 / °",
                current,
                -180.0,
                180.0,
                3,
                apply_value,
                10.0,
                extra_widgets=[("移動する原子", move_combo), ("フラグメント移動", fragment_checkbox)],
            )

    # ------------------------------------------------------------------
    # View / coordinates / summary
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Preferences / help
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Tree / state updates
    # ------------------------------------------------------------------
