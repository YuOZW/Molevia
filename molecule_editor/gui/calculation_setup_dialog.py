from __future__ import annotations

import logging
import os
import re
import shlex
import shutil
import sys
from pathlib import Path
from typing import Iterable, Optional

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.core.calculation_input import (
    CalculationInput,
    GaussianOptions,
    JobStep,
    JobType,
    Link0Options,
    ModRedundantBlock,
    Program,
    SCFOptions,
    TDOptions,
    XtbOptions,
    coordinates_from_molecule,
    sanitize_title,
)
from molecule_editor.core.calculation_jobs import CalculationJobState, CalculationJobStatus
from molecule_editor.core.psi4_options import Psi4Options
from molecule_editor.core.lammps_options import LammpsOptions
from molecule_editor.core.calculation_profiles import (
    load_calculation_profile,
    profile_from_calculation_input,
    save_calculation_profile,
)
from molecule_editor.core.gaussian_input_writer import gaussian_input_text, write_gaussian_input
from molecule_editor.core.models import Molecule
from molecule_editor.core.preferences_runtime import remote_memory_gb
from molecule_editor.core.xtb_input_writer import write_xtb_input, xtb_command_line, xtb_preview_text, xtb_run_args
from molecule_editor.core.psi4_input_writer import psi4_input_text, write_psi4_input
from molecule_editor.core.lammps_input_writer import lammps_input_text, write_lammps_input
from molecule_editor.gui.app_icon import apply_app_icon
from molecule_editor.gui.calculation_setup.basic_tab import job_type_from_label
from molecule_editor.gui.calculation_setup.execution_tab import (
    default_gaussian_executable,
    default_lammps_executable,
    default_psi4_executable,
    default_xtb_executable,
)
from molecule_editor.gui.calculation_setup.execution_controller import CalculationSetupExecutionMixin
from molecule_editor.gui.calculation_setup.legacy_keywords import CalculationSetupLegacyKeywordMixin
from molecule_editor.gui.calculation_setup.constraints_panel import CalculationSetupConstraintsMixin
from molecule_editor.gui.calculation_setup.input_model import CalculationSetupInputModelMixin
from molecule_editor.gui.calculation_setup.preview_panel import CalculationSetupPreviewMixin
from molecule_editor.gui.calculation_setup.gaussian_workflow_tools import GaussianWorkflowToolsMixin
from molecule_editor.gui.calculation_setup.templates_panel import CalculationSetupTemplatesMixin
from molecule_editor.gui.calculation_setup.grrm17_tab import Grrm17TabMixin
from molecule_editor.gui.calculation_setup.program_switching import CalculationSetupProgramSwitchingMixin

_LOG = logging.getLogger(__name__)


class CalculationSetupDialog(CalculationSetupPreviewMixin, CalculationSetupInputModelMixin, Grrm17TabMixin, CalculationSetupProgramSwitchingMixin, CalculationSetupConstraintsMixin, GaussianWorkflowToolsMixin, CalculationSetupTemplatesMixin, CalculationSetupExecutionMixin, CalculationSetupLegacyKeywordMixin, QtWidgets.QDialog):
    """Computational-chemistry input setup and lightweight job-control window.

    The dialog keeps the existing safe input-preview workflow, and adds optional
    file writing / local external-program execution.  Gaussian or xTB may be
    absent on a user machine; in that case input generation still works.
    """

    resultFilesReady = QtCore.Signal(list)

    GAUSSIAN_METHODS = [
        "B3LYP",
        "B3LYP-D3BJ",
        "PBE0",
        "PBE",
        "M06-2X",
        "wB97X-D",
        "HF",
        "MP2",
        "CCSD(T)",
        "ユーザー定義",
    ]
    XTB_METHODS = ["GFN2-xTB", "GFN1-xTB", "GFN0-xTB", "GFN-FF", "ユーザー定義"]

    GAUSSIAN_JOB_TYPES = ["SP", "Opt", "Freq", "Opt+Freq", "TD", "NMR", "IRC", "Scan"]
    XTB_JOB_TYPES = ["エネルギー計算", "構造最適化", "振動数計算", "構造最適化＋振動数計算"]
    PSI4_JOB_TYPES = ["エネルギー計算", "構造最適化", "振動数計算", "構造最適化＋振動数計算"]
    LAMMPS_JOB_TYPES = ["エネルギー計算", "構造最適化"]
    GRRM17_JOB_TYPES = ["MIN", "FREQ", "SADDLE", "IRC", "MC-AFIR", "SC-AFIR", "DS-AFIR", "LUP", "RePATH", "ReStruct", "ReEnergy"]

    SPIN_RESTRICTIONS = ["デフォルトスピン", "制限", "非制限", "制限開核"]
    BASIS_SETS = ["6-31G(d)", "6-31+G(d,p)", "def2-SVP", "def2-TZVP", "cc-pVDZ", "cc-pVTZ", "未指定", "ユーザー定義"]
    GAUSSIAN_SOLVENT_METHODS = ["なし", "SMD", "IEFPCM", "CPCM", "PCM"]
    XTB_SOLVENT_METHODS = ["なし", "GBSA", "ALPB"]
    SOLVENTS = [
        "なし",
        "water",
        "methanol",
        "ethanol",
        "acetonitrile",
        "acetone",
        "THF",
        "DMSO",
        "DMF",
        "chloroform",
        "dichloromethane",
        "benzene",
        "toluene",
        "diethyl ether",
        "hexane",
    ]

    def __init__(self, molecule: Optional[Molecule] = None, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        apply_app_icon(self)
        self.molecule = molecule
        self.setWindowTitle("計算をセットアップ")
        # Keep the first-open geometry comfortably compact while allowing all
        # setup pages to grow through the dialog's shared scroll area.
        self.resize(900, 600)
        self.setMinimumSize(720, 480)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self._process: Optional[QtCore.QProcess] = None
        self._run_log_path: Optional[Path] = None
        self._last_result_candidates: list[str] = []
        self._job_state = CalculationJobState()
        self._remote_profiles = []
        self._job_dashboard_model = None
        self._job_dashboard_dialog = None
        self._gaussian_link1_plan = None
        self._gaussian_postprocess_formchk = False
        self._gaussian_postprocess_cube_requests = ()
        self._gaussian_postprocess_mo_indices = ()
        self._td_auto_enabled = False

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(10)

        scroll = QtWidgets.QScrollArea()
        scroll.setObjectName("calculation_setup_scroll_area")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        content = QtWidgets.QWidget()
        content.setMinimumWidth(760)
        content_layout = QtWidgets.QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(10)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        title = QtWidgets.QLabel("計算化学セットアップ")
        title_font = title.font()
        title_font.setPointSize(title_font.pointSize() + 2)
        title_font.setBold(True)
        title.setFont(title_font)
        content_layout.addWidget(title)

        self.molecule_label = QtWidgets.QLabel()
        self.molecule_label.setWordWrap(True)
        content_layout.addWidget(self.molecule_label)
        self.import_notice_label = QtWidgets.QLabel()
        self.import_notice_label.setWordWrap(True)
        self.import_notice_label.setStyleSheet("color: #7a5b00;")
        self.import_notice_label.hide()
        content_layout.addWidget(self.import_notice_label)

        top_form = QtWidgets.QFormLayout()
        top_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        self.program_combo = QtWidgets.QComboBox()
        self.program_combo.addItems(["Gaussian", "GRRM17", "xTB", "PSI4", "LAMMPS"])
        top_form.addRow("計算プログラム", self.program_combo)
        content_layout.addLayout(top_form)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self._create_job_type_tab(), "ジョブタイプ")
        self.tabs.addTab(self._create_method_tab(), "メソッド")
        self.tabs.addTab(self._create_advanced_tab(), "詳細設定")
        self.tabs.addTab(self._create_input_text_tab(), "インプットテキスト")
        self.tabs.addTab(self._create_execution_tab(), "実行管理")
        content_layout.addWidget(self.tabs, 1)

        note = QtWidgets.QLabel(
            "入力ファイルの作成は常に利用できます。Gaussianの実行はリモート投入を標準とし、xTBはローカル/リモート運用へ段階対応します。"
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #666;")
        content_layout.addWidget(note)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Close).setText("閉じる")
        buttons.rejected.connect(self.close)
        outer.addWidget(buttons)

        self._connect_signals()
        self.set_molecule(molecule)
        self._on_program_changed()
        self._sync_execution_defaults()
        self._refresh_job_status_label()

    def _create_job_type_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        form_box = QtWidgets.QGroupBox("ジョブタイプ")
        form = QtWidgets.QFormLayout(form_box)
        form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)

        self.job_combo = QtWidgets.QComboBox()
        self.job_combo.setObjectName("gaussian_job_type_selector")
        self.job_combo.addItems(self.GAUSSIAN_JOB_TYPES)
        self.job_combo.setCurrentText("Opt")
        form.addRow("ジョブタイプ", self.job_combo)
        layout.addWidget(form_box)

        self.gaussian_job_box = QtWidgets.QGroupBox("Gaussian専用ジョブ設定")
        gaussian_form = QtWidgets.QFormLayout(self.gaussian_job_box)
        gaussian_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)

        self.excited_state_check = QtWidgets.QCheckBox("励起状態の計算を実行する")
        gaussian_form.addRow("励起状態", self.excited_state_check)

        self.td_nstates_spin = QtWidgets.QSpinBox()
        self.td_nstates_spin.setRange(1, 200)
        self.td_nstates_spin.setValue(10)
        self.td_nstates_label, _ = self._add_form_row(gaussian_form, "TD状態数", self.td_nstates_spin)

        self.td_root_spin = QtWidgets.QSpinBox()
        self.td_root_spin.setRange(1, 200)
        self.td_root_spin.setValue(1)
        self.td_root_label, _ = self._add_form_row(gaussian_form, "TD Root", self.td_root_spin)

        self.td_spin_combo = QtWidgets.QComboBox()
        self.td_spin_combo.addItems(["指定なし", "Singlets", "Triplets"])
        self.td_spin_label, _ = self._add_form_row(gaussian_form, "TDスピン", self.td_spin_combo)

        self.irc_direction_combo = QtWidgets.QComboBox()
        self.irc_direction_combo.addItems(["順方向", "逆方向"])
        self.irc_direction_label, _ = self._add_form_row(gaussian_form, "IRC方向", self.irc_direction_combo)

        self.irc_maxpoints_spin = QtWidgets.QSpinBox()
        self.irc_maxpoints_spin.setRange(1, 1000)
        self.irc_maxpoints_spin.setValue(50)
        self.irc_maxpoints_label, _ = self._add_form_row(gaussian_form, "IRC最大点数", self.irc_maxpoints_spin)

        layout.addWidget(self.gaussian_job_box)

        self.xtb_job_box = QtWidgets.QGroupBox("xTB専用ジョブ設定")
        xtb_form = QtWidgets.QFormLayout(self.xtb_job_box)
        xtb_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)

        self.xtb_opt_level_combo = QtWidgets.QComboBox()
        self.xtb_opt_level_combo.addItems(["normal", "crude", "sloppy", "loose", "tight", "verytight", "extreme"])
        self.xtb_opt_level_label, _ = self._add_form_row(xtb_form, "最適化レベル", self.xtb_opt_level_combo)

        self.xtb_hessian_after_opt_check = QtWidgets.QCheckBox("構造最適化後にHessian計算も行う")
        self.xtb_hessian_after_opt_check.setToolTip("ジョブタイプが構造最適化のときに --hess を追加します。")
        xtb_form.addRow("Hessian", self.xtb_hessian_after_opt_check)

        layout.addWidget(self.xtb_job_box)

        layout.addWidget(self._create_grrm_job_box())
        layout.addWidget(self._create_grrm_add_interaction_box())
        layout.addStretch(1)
        return tab

    def _create_method_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        common_box = QtWidgets.QGroupBox("共通設定")
        common_form = QtWidgets.QFormLayout(common_box)
        common_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)

        self.charge_spin = QtWidgets.QSpinBox()
        self.charge_spin.setObjectName("gaussian_charge_editor")
        self.charge_spin.setRange(-99, 99)
        self.charge_spin.setValue(0)
        common_form.addRow("電荷", self.charge_spin)

        self.multiplicity_spin = QtWidgets.QSpinBox()
        self.multiplicity_spin.setObjectName("gaussian_multiplicity_editor")
        self.multiplicity_spin.setRange(1, 20)
        self.multiplicity_spin.setValue(1)
        common_form.addRow("スピン多重度", self.multiplicity_spin)

        layout.addWidget(common_box)

        self.gaussian_method_box = QtWidgets.QGroupBox("Gaussian専用メソッド設定")
        gaussian_form = QtWidgets.QFormLayout(self.gaussian_method_box)
        gaussian_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)

        self.gaussian_method_combo = QtWidgets.QComboBox()
        self.gaussian_method_combo.setObjectName("gaussian_method_selector")
        self.gaussian_method_combo.setEditable(True)
        self.gaussian_method_combo.addItems(self.GAUSSIAN_METHODS)
        gaussian_form.addRow("計算メソッド", self.gaussian_method_combo)

        self.restriction_combo = QtWidgets.QComboBox()
        self.restriction_combo.addItems(self.SPIN_RESTRICTIONS)
        gaussian_form.addRow("制限", self.restriction_combo)

        self.basis_combo = QtWidgets.QComboBox()
        self.basis_combo.setObjectName("gaussian_basis_selector")
        self.basis_combo.setEditable(True)
        self.basis_combo.addItems(self.BASIS_SETS)
        gaussian_form.addRow("基底関数", self.basis_combo)

        self.dispersion_combo = QtWidgets.QComboBox()
        self.dispersion_combo.addItems(["なし", "D3BJ", "D3", "D2"])
        gaussian_form.addRow("分散補正", self.dispersion_combo)

        self.gaussian_solvent_method_combo = QtWidgets.QComboBox()
        self.gaussian_solvent_method_combo.addItems(self.GAUSSIAN_SOLVENT_METHODS)
        gaussian_form.addRow("溶媒メソッド", self.gaussian_solvent_method_combo)

        self.gaussian_solvent_combo = QtWidgets.QComboBox()
        self.gaussian_solvent_combo.setEditable(True)
        self.gaussian_solvent_combo.addItems(self.SOLVENTS)
        gaussian_form.addRow("溶媒", self.gaussian_solvent_combo)

        layout.addWidget(self.gaussian_method_box)

        self.xtb_method_box = QtWidgets.QGroupBox("xTB専用メソッド設定")
        xtb_form = QtWidgets.QFormLayout(self.xtb_method_box)
        xtb_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)

        self.xtb_method_combo = QtWidgets.QComboBox()
        self.xtb_method_combo.setEditable(True)
        self.xtb_method_combo.addItems(self.XTB_METHODS)
        xtb_form.addRow("xTBメソッド", self.xtb_method_combo)

        self.xtb_solvent_method_combo = QtWidgets.QComboBox()
        self.xtb_solvent_method_combo.addItems(self.XTB_SOLVENT_METHODS)
        xtb_form.addRow("溶媒メソッド", self.xtb_solvent_method_combo)

        self.xtb_solvent_combo = QtWidgets.QComboBox()
        self.xtb_solvent_combo.setEditable(True)
        self.xtb_solvent_combo.addItems(self.SOLVENTS)
        xtb_form.addRow("溶媒", self.xtb_solvent_combo)

        layout.addWidget(self.xtb_method_box)

        layout.addWidget(self._create_grrm_method_box())
        layout.addStretch(1)
        return tab

    def _create_advanced_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        self.gaussian_advanced_box = QtWidgets.QGroupBox("Gaussian専用詳細設定")
        gaussian_form = QtWidgets.QFormLayout(self.gaussian_advanced_box)
        gaussian_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)

        self.nproc_spin = QtWidgets.QSpinBox()
        self.nproc_spin.setObjectName("gaussian_nprocshared_editor")
        self.nproc_spin.setRange(1, 256)
        remote_defaults = getattr(getattr(self.parent(), "preferences", None), "remote_defaults", None)
        self.nproc_spin.setValue(max(1, min(256, int(getattr(remote_defaults, "ncores", 4) or 4))))
        gaussian_form.addRow("CPUコア数", self.nproc_spin)

        self.memory_spin = QtWidgets.QSpinBox()
        self.memory_spin.setObjectName("gaussian_memory_editor")
        self.memory_spin.setRange(1, 4096)
        self.memory_spin.setValue(max(1, min(4096, remote_memory_gb(getattr(remote_defaults, "memory", "8 GB"), default=8))))
        self.memory_spin.setSuffix(" GB")
        gaussian_form.addRow("メモリ", self.memory_spin)

        self.chk_name_edit = QtWidgets.QLineEdit()
        self.chk_name_edit.setObjectName("gaussian_chk_editor")
        self.chk_name_edit.setPlaceholderText("空欄の場合は分子名.chk")
        gaussian_form.addRow("chkファイル名", self.chk_name_edit)

        self.oldchk_name_edit = QtWidgets.QLineEdit()
        self.oldchk_name_edit.setObjectName("gaussian_oldchk_editor")
        self.oldchk_name_edit.setPlaceholderText("Guess=Readなどで使う既存chk。空欄なら未指定")
        gaussian_form.addRow("oldchkファイル名", self.oldchk_name_edit)

        self.rwf_name_edit = QtWidgets.QLineEdit()
        self.rwf_name_edit.setPlaceholderText("空欄なら未指定")
        gaussian_form.addRow("rwf指定", self.rwf_name_edit)

        self.scf_combo = QtWidgets.QComboBox()
        self.scf_combo.addItems(["デフォルト", "Tight", "VeryTight", "QC", "XQC"])
        gaussian_form.addRow("SCF", self.scf_combo)

        self.scf_max_cycles_spin = QtWidgets.QSpinBox()
        self.scf_max_cycles_spin.setRange(1, 10000)
        self.scf_max_cycles_spin.setValue(128)
        gaussian_form.addRow("SCF最大サイクル", self.scf_max_cycles_spin)

        self.integral_grid_combo = QtWidgets.QComboBox()
        self.integral_grid_combo.addItems(["デフォルト", "UltraFine", "SuperFineGrid", "Fine", "Coarse"])
        gaussian_form.addRow("積分グリッド", self.integral_grid_combo)

        self.opt_convergence_combo = QtWidgets.QComboBox()
        self.opt_convergence_combo.addItems(["デフォルト", "Loose", "Tight", "VeryTight", "CalcFC", "CalcAll", "TS", "QST2", "QST3"])
        gaussian_form.addRow("Optオプション", self.opt_convergence_combo)

        self.scan_modredundant_edit = QtWidgets.QPlainTextEdit()
        self.scan_modredundant_edit.setMaximumHeight(72)
        self.scan_modredundant_edit.setPlaceholderText("ModRedundant/Scan/Freeze指定。例: B 1 2 S 20 0.05")
        modred_widget = QtWidgets.QWidget()
        modred_layout = QtWidgets.QVBoxLayout(modred_widget)
        modred_layout.setContentsMargins(0, 0, 0, 0)
        modred_layout.addWidget(self.scan_modredundant_edit)
        self.modredundant_editor_button = QtWidgets.QPushButton("選択/番号から制約・Scanを作成...")
        self.modredundant_editor_button.clicked.connect(self._open_modredundant_editor)
        modred_layout.addWidget(self.modredundant_editor_button)
        gaussian_form.addRow("ModRedundant", modred_widget)

        self.freq_option_combo = QtWidgets.QComboBox()
        self.freq_option_combo.addItems(["デフォルト", "NoRaman", "Raman", "Anharmonic"])
        gaussian_form.addRow("Freqオプション", self.freq_option_combo)

        self.pop_analysis_combo = QtWidgets.QComboBox()
        self.pop_analysis_combo.addItems(["なし", "Pop=Full", "Pop=NBO", "Pop=MK", "Pop=Hirshfeld"])
        gaussian_form.addRow("電荷/軌道解析", self.pop_analysis_combo)

        self.guess_combo = QtWidgets.QComboBox()
        self.guess_combo.addItems(["デフォルト", "Guess=Huckel", "Guess=Mix", "Guess=Read"])
        gaussian_form.addRow("初期Guess", self.guess_combo)

        self.extra_keywords_edit = QtWidgets.QLineEdit()
        self.extra_keywords_edit.setPlaceholderText("Gaussian追加キーワード")
        gaussian_form.addRow("追加キーワード", self.extra_keywords_edit)

        self.additional_input_edit = QtWidgets.QPlainTextEdit()
        self.additional_input_edit.setMaximumHeight(72)
        self.additional_input_edit.setPlaceholderText("Gen basis/ECP、PCM追加指定など、座標後に挿入する追加入力")
        gaussian_form.addRow("座標後追加入力", self.additional_input_edit)

        gaussian_tools = QtWidgets.QHBoxLayout()
        for text, slot in [
            ("Routeビルダー...", self._open_gaussian_route_builder),
            ("Link1ステップ...", self._open_gaussian_link1_editor),
            ("FCHK/Cube後処理...", self._open_gaussian_postprocess_panel),
            ("キーワードヘルプ...", self._open_gaussian_keyword_help),
        ]:
            button = QtWidgets.QPushButton(text)
            button.clicked.connect(slot)
            gaussian_tools.addWidget(button)
        gaussian_tools.addStretch(1)
        gaussian_form.addRow("Gaussianツール", gaussian_tools)

        layout.addWidget(self.gaussian_advanced_box)
        layout.addWidget(self._create_grrm_guided_options_box())

        self.xtb_advanced_box = QtWidgets.QGroupBox("xTB専用詳細設定")
        xtb_form = QtWidgets.QFormLayout(self.xtb_advanced_box)
        xtb_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)

        self.xtb_parallel_spin = QtWidgets.QSpinBox()
        self.xtb_parallel_spin.setRange(1, 256)
        self.xtb_parallel_spin.setValue(4)
        xtb_form.addRow("並列数", self.xtb_parallel_spin)

        self.xtb_accuracy_spin = QtWidgets.QDoubleSpinBox()
        self.xtb_accuracy_spin.setRange(0.01, 100.0)
        self.xtb_accuracy_spin.setDecimals(2)
        self.xtb_accuracy_spin.setValue(1.0)
        xtb_form.addRow("精度 --acc", self.xtb_accuracy_spin)

        self.xtb_etemp_spin = QtWidgets.QSpinBox()
        self.xtb_etemp_spin.setRange(0, 10000)
        self.xtb_etemp_spin.setValue(300)
        self.xtb_etemp_spin.setSuffix(" K")
        xtb_form.addRow("電子温度", self.xtb_etemp_spin)

        self.xtb_iterations_spin = QtWidgets.QSpinBox()
        self.xtb_iterations_spin.setRange(1, 10000)
        self.xtb_iterations_spin.setValue(250)
        xtb_form.addRow("SCC最大反復", self.xtb_iterations_spin)

        self.xtb_gradient_check = QtWidgets.QCheckBox("勾配ファイルを出力する")
        xtb_form.addRow("勾配", self.xtb_gradient_check)

        self.xtb_extra_flags_edit = QtWidgets.QLineEdit()
        self.xtb_extra_flags_edit.setPlaceholderText("xTB追加フラグ")
        xtb_form.addRow("追加フラグ", self.xtb_extra_flags_edit)

        self.xtb_constraints_edit = QtWidgets.QPlainTextEdit()
        self.xtb_constraints_edit.setObjectName("xtb_constraints_editor")
        self.xtb_constraints_edit.setMaximumHeight(90)
        self.xtb_constraints_edit.setPlaceholderText("xcontrolの$constrainブロック内に記述。例: distance: 1, 2, auto")
        xtb_form.addRow("構造制約", self.xtb_constraints_edit)

        self.xtb_md_enabled_check = QtWidgets.QCheckBox("分子動力学テンプレートを有効にする")
        self.xtb_md_enabled_check.setObjectName("xtb_md_enabled")
        xtb_form.addRow("MD", self.xtb_md_enabled_check)
        self.xtb_md_temperature_spin = QtWidgets.QDoubleSpinBox()
        self.xtb_md_temperature_spin.setObjectName("xtb_md_temperature")
        self.xtb_md_temperature_spin.setRange(0.01, 10000.0)
        self.xtb_md_temperature_spin.setDecimals(2)
        self.xtb_md_temperature_spin.setValue(300.0)
        xtb_form.addRow("MD温度 (K)", self.xtb_md_temperature_spin)
        self.xtb_md_time_spin = QtWidgets.QDoubleSpinBox()
        self.xtb_md_time_spin.setObjectName("xtb_md_time_ps")
        self.xtb_md_time_spin.setRange(0.001, 100000.0)
        self.xtb_md_time_spin.setDecimals(3)
        self.xtb_md_time_spin.setValue(5.0)
        xtb_form.addRow("MD時間 (ps)", self.xtb_md_time_spin)
        self.xtb_md_timestep_spin = QtWidgets.QDoubleSpinBox()
        self.xtb_md_timestep_spin.setObjectName("xtb_md_timestep_fs")
        self.xtb_md_timestep_spin.setRange(0.001, 10000.0)
        self.xtb_md_timestep_spin.setDecimals(3)
        self.xtb_md_timestep_spin.setValue(1.0)
        xtb_form.addRow("MD刻み幅 (fs)", self.xtb_md_timestep_spin)
        self.xtb_md_dump_spin = QtWidgets.QDoubleSpinBox()
        self.xtb_md_dump_spin.setObjectName("xtb_md_dump_fs")
        self.xtb_md_dump_spin.setRange(0.001, 100000.0)
        self.xtb_md_dump_spin.setDecimals(3)
        self.xtb_md_dump_spin.setValue(50.0)
        xtb_form.addRow("MD出力間隔 (fs)", self.xtb_md_dump_spin)

        layout.addWidget(self.xtb_advanced_box)

        layout.addWidget(self._create_grrm_advanced_box())

        self.common_note_box = QtWidgets.QGroupBox("共通メモ")
        common_form = QtWidgets.QFormLayout(self.common_note_box)
        common_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        self.job_note_edit = QtWidgets.QPlainTextEdit()
        self.job_note_edit.setMaximumHeight(72)
        self.job_note_edit.setPlaceholderText("この計算に関するメモ。入力ファイルには自動挿入されません。")
        common_form.addRow("メモ", self.job_note_edit)
        layout.addWidget(self.common_note_box)

        layout.addStretch(1)
        return tab


    def _create_execution_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        location_box = QtWidgets.QGroupBox("保存先 / 実行ファイル")
        form = QtWidgets.QFormLayout(location_box)
        form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)

        work_dir_row = QtWidgets.QHBoxLayout()
        self.work_dir_edit = QtWidgets.QLineEdit()
        browse_work_button = QtWidgets.QPushButton("参照...")
        browse_work_button.clicked.connect(self._browse_work_dir)
        work_dir_row.addWidget(self.work_dir_edit, 1)
        work_dir_row.addWidget(browse_work_button)
        form.addRow("作業フォルダ", work_dir_row)

        gaussian_exe_row = QtWidgets.QHBoxLayout()
        self.gaussian_exe_edit = QtWidgets.QLineEdit()
        self.gaussian_exe_edit.setPlaceholderText("g16 / g09 / gaussian のパス。空欄ならPATHから探索")
        browse_gaussian_button = QtWidgets.QPushButton("参照...")
        browse_gaussian_button.clicked.connect(lambda: self._browse_executable(self.gaussian_exe_edit))
        gaussian_exe_row.addWidget(self.gaussian_exe_edit, 1)
        gaussian_exe_row.addWidget(browse_gaussian_button)
        form.addRow("Gaussian実行ファイル", gaussian_exe_row)

        xtb_exe_row = QtWidgets.QHBoxLayout()
        self.xtb_exe_edit = QtWidgets.QLineEdit()
        self.xtb_exe_edit.setPlaceholderText("xtb のパス。空欄ならPATHまたは同梱vendorから探索")
        browse_xtb_button = QtWidgets.QPushButton("参照...")
        browse_xtb_button.clicked.connect(lambda: self._browse_executable(self.xtb_exe_edit))
        xtb_exe_row.addWidget(self.xtb_exe_edit, 1)
        xtb_exe_row.addWidget(browse_xtb_button)
        form.addRow("xTB実行ファイル", xtb_exe_row)

        psi4_exe_row = QtWidgets.QHBoxLayout()
        self.psi4_exe_edit = QtWidgets.QLineEdit()
        self.psi4_exe_edit.setPlaceholderText("psi4 のパス。空欄ならPATHから探索")
        browse_psi4_button = QtWidgets.QPushButton("参照...")
        browse_psi4_button.clicked.connect(lambda: self._browse_executable(self.psi4_exe_edit))
        psi4_exe_row.addWidget(self.psi4_exe_edit, 1)
        psi4_exe_row.addWidget(browse_psi4_button)
        form.addRow("PSI4実行ファイル", psi4_exe_row)

        lammps_exe_row = QtWidgets.QHBoxLayout()
        self.lammps_exe_edit = QtWidgets.QLineEdit()
        self.lammps_exe_edit.setPlaceholderText("lmp / lmp_mpi / lammps のパス。空欄ならPATHから探索")
        browse_lammps_button = QtWidgets.QPushButton("参照...")
        browse_lammps_button.clicked.connect(lambda: self._browse_executable(self.lammps_exe_edit))
        lammps_exe_row.addWidget(self.lammps_exe_edit, 1)
        lammps_exe_row.addWidget(browse_lammps_button)
        form.addRow("LAMMPS実行ファイル", lammps_exe_row)

        layout.addWidget(location_box)

        files_box = QtWidgets.QGroupBox("入力/ログファイル")
        files_form = QtWidgets.QFormLayout(files_box)
        files_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        self.input_file_edit = QtWidgets.QLineEdit()
        self.output_log_edit = QtWidgets.QLineEdit()
        files_form.addRow("入力ファイル名", self.input_file_edit)
        files_form.addRow("ログファイル名", self.output_log_edit)
        self.auto_load_results_check = QtWidgets.QCheckBox("終了後に読み込み可能な結果ファイルを自動で開く")
        self.auto_load_results_check.setChecked(True)
        files_form.addRow("結果読み込み", self.auto_load_results_check)
        layout.addWidget(files_box)

        layout.addWidget(self._create_template_box())

        profile_box = QtWidgets.QGroupBox("計算プロファイル")
        profile_layout = QtWidgets.QHBoxLayout(profile_box)
        self.save_profile_button = QtWidgets.QPushButton("プロファイル保存...")
        self.load_profile_button = QtWidgets.QPushButton("プロファイル読込...")
        self.save_profile_button.clicked.connect(self._save_profile)
        self.load_profile_button.clicked.connect(self._load_profile)
        profile_layout.addWidget(self.save_profile_button)
        profile_layout.addWidget(self.load_profile_button)
        profile_layout.addStretch(1)
        layout.addWidget(profile_box)

        remote_box = QtWidgets.QGroupBox("リモートジョブ")
        remote_layout = QtWidgets.QVBoxLayout(remote_box)
        remote_form = QtWidgets.QFormLayout()
        remote_form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        remote_row = QtWidgets.QHBoxLayout()
        self.remote_profile_combo = QtWidgets.QComboBox()
        self.remote_profile_combo.currentTextChanged.connect(lambda _text: self._update_remote_profile_summary())
        self.load_remote_profiles_button = QtWidgets.QPushButton("リモートプロファイル読込...")
        self.manage_remote_profiles_button = QtWidgets.QPushButton("Profile管理...")
        self.load_remote_profiles_button.clicked.connect(self._load_remote_profiles_file)
        self.manage_remote_profiles_button.clicked.connect(self._manage_remote_profiles)
        remote_row.addWidget(self.remote_profile_combo, 1)
        remote_row.addWidget(self.load_remote_profiles_button)
        remote_row.addWidget(self.manage_remote_profiles_button)
        remote_form.addRow("プロファイル", remote_row)
        self.remote_profile_summary_label = QtWidgets.QLabel()
        self.remote_profile_summary_label.setWordWrap(True)
        remote_form.addRow("接続先", self.remote_profile_summary_label)
        remote_layout.addLayout(remote_form)
        remote_buttons = QtWidgets.QHBoxLayout()
        self.remote_preview_button = QtWidgets.QPushButton("投入プレビュー...")
        self.remote_submit_button = QtWidgets.QPushButton("リモート投入")
        self.job_dashboard_button = QtWidgets.QPushButton("ジョブダッシュボード")
        self.remote_preview_button.clicked.connect(self._show_remote_submit_preview)
        self.remote_submit_button.clicked.connect(self._submit_remote_job_from_dialog)
        self.job_dashboard_button.clicked.connect(self._show_job_dashboard)
        remote_buttons.addWidget(self.remote_preview_button)
        remote_buttons.addWidget(self.remote_submit_button)
        remote_buttons.addWidget(self.job_dashboard_button)
        remote_buttons.addStretch(1)
        remote_layout.addLayout(remote_buttons)
        self.remote_status_label = QtWidgets.QLabel("リモート: 未投入")
        self.remote_status_label.setWordWrap(True)
        remote_layout.addWidget(self.remote_status_label)
        layout.addWidget(remote_box)
        self._refresh_remote_profile_combo()

        button_row = QtWidgets.QHBoxLayout()
        self.save_input_button = QtWidgets.QPushButton("入力を保存")
        self.run_button = QtWidgets.QPushButton("実行 / Gaussianはリモート投入")
        self.stop_button = QtWidgets.QPushButton("停止")
        self.stop_button.setEnabled(False)
        self.load_results_button = QtWidgets.QPushButton("結果を読み込み")
        self.save_input_button.clicked.connect(self.save_input_files)
        self.run_button.clicked.connect(self.run_current_job)
        self.stop_button.clicked.connect(self.stop_current_job)
        self.load_results_button.clicked.connect(self.load_result_files)
        button_row.addWidget(self.save_input_button)
        button_row.addWidget(self.run_button)
        button_row.addWidget(self.stop_button)
        button_row.addWidget(self.load_results_button)
        button_row.addStretch(1)
        layout.addLayout(button_row)

        self.run_status_label = QtWidgets.QLabel("未実行")
        self.run_status_label.setWordWrap(True)
        layout.addWidget(self.run_status_label)

        self.run_log_edit = QtWidgets.QPlainTextEdit()
        self.run_log_edit.setReadOnly(True)
        self.run_log_edit.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        self.run_log_edit.setPlaceholderText("外部プログラムの標準出力/標準エラーをここに表示します。")
        font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
        self.run_log_edit.setFont(font)
        layout.addWidget(self.run_log_edit, 1)
        return tab

    def _refresh_job_status_label(self) -> None:
        if hasattr(self, "run_status_label"):
            self.run_status_label.setText(self._job_state.summary())

    def _set_job_state(self, status: CalculationJobStatus, *, message: str = "", result_files: Iterable[str | Path] = ()) -> None:
        program = self.program_combo.currentText() if hasattr(self, "program_combo") else self._job_state.program
        if status == CalculationJobStatus.INPUT_SAVE_FAILED:
            self._job_state.mark_input_save_failed(message)
        elif status == CalculationJobStatus.EXECUTABLE_MISSING:
            self._job_state.mark_executable_missing(program=program, message=message)
        elif status == CalculationJobStatus.STOPPING:
            self._job_state.request_stop()
        elif status == CalculationJobStatus.ERROR:
            self._job_state.error(message)
        elif status == CalculationJobStatus.RESULTS_REQUESTED:
            self._job_state.mark_results_requested(result_files)
        else:
            self._job_state.status = status
            if program:
                self._job_state.program = program
            if message:
                self._job_state.error_message = message
        self._refresh_job_status_label()

    def _add_form_row(self, form: QtWidgets.QFormLayout, label_text: str, widget: QtWidgets.QWidget):
        label = QtWidgets.QLabel(label_text)
        form.addRow(label, widget)
        return label, widget

    def _connect_signals(self) -> None:
        self.program_combo.currentTextChanged.connect(self._on_program_changed)
        self.job_combo.currentTextChanged.connect(self._on_job_changed)
        self.excited_state_check.toggled.connect(self._on_excited_state_toggled)

        for widget in self.findChildren(QtWidgets.QWidget):
            if widget is self.input_text_edit:
                continue
            if isinstance(widget, QtWidgets.QComboBox):
                widget.currentTextChanged.connect(self.update_input_text)
                if widget.isEditable() and widget.lineEdit() is not None:
                    widget.lineEdit().textChanged.connect(self.update_input_text)
            elif isinstance(widget, QtWidgets.QSpinBox):
                widget.valueChanged.connect(self.update_input_text)
            elif isinstance(widget, QtWidgets.QDoubleSpinBox):
                widget.valueChanged.connect(self.update_input_text)
            elif isinstance(widget, QtWidgets.QLineEdit):
                widget.textChanged.connect(self.update_input_text)
            elif isinstance(widget, QtWidgets.QCheckBox):
                widget.toggled.connect(self.update_input_text)
            elif isinstance(widget, QtWidgets.QPlainTextEdit) and widget not in {
                getattr(self, "run_log_edit", None),
                getattr(self, "route_preview_edit", None),
                getattr(self, "validation_summary_edit", None),
            }:
                widget.textChanged.connect(self.update_input_text)

    def _on_excited_state_toggled(self, _checked: bool) -> None:
        """Record a user choice so only TD's automatic check is cleared later."""

        self._td_auto_enabled = False
        self._on_job_changed()

    def set_molecule(self, molecule: Optional[Molecule]) -> None:
        self.molecule = molecule
        if hasattr(self, "grrm_parts_table"):
            self._initialize_grrm_parts_from_molecule()
        mol_name = getattr(molecule, "name", "") if molecule is not None else ""
        mol_path = getattr(molecule, "path", "") if molecule is not None else ""
        mol_text = mol_name or mol_path or "未選択"
        self.molecule_label.setText(f"対象構造: {mol_text}")
        self.update_input_text()
        self._sync_execution_defaults()

    # ------------------------------------------------------------------
    # Input saving and external job execution
    # ------------------------------------------------------------------
