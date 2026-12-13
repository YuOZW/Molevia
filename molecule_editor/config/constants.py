from __future__ import annotations

import os
from pathlib import Path

BOHR_TO_ANGSTROM = 0.529177210903

DEFAULT_ELEMENT_CONFIG_PATH = Path(__file__).resolve().parents[1] / "element_config.json"
# Packaged defaults must never double as mutable user settings.  Keeping the
# two paths separate prevents a preferences save (or a test run) from changing
# the defaults shipped in the application.
PACKAGED_APP_SETTINGS_PATH = Path(__file__).resolve().parents[1] / "app_settings.json"
_USER_CONFIG_ROOT = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")) / "Molevia"
DEFAULT_APP_SETTINGS_PATH = Path(os.environ.get("MOLEVIA_APP_SETTINGS_PATH", "")).expanduser() if os.environ.get("MOLEVIA_APP_SETTINGS_PATH", "").strip() else _USER_CONFIG_ROOT / "app_settings.json"
DEFAULT_BUILDER_ELEMENT_CONFIG_PATH = Path(__file__).resolve().parents[1] / "builder_elements.json"
DEFAULT_FUNCTIONAL_GROUP_CONFIG_PATH = Path(__file__).resolve().parents[1] / "functional_groups.json"

# Internal values. GUI labels are Japanese, but rendering code uses these stable keys.
DISPLAY_MODES = ["Ball-and-stick", "CPK", "VDW", "Line"]
DISPLAY_MODE_LABELS = {
    "Ball-and-stick": "棒球モデル",
    "CPK": "CPKモデル",
    "VDW": "VDWモデル",
    "Line": "線モデル",
}
COLOR_MODES = ["Default", "Monochrome"]
COLOR_MODE_LABELS = {
    "Default": "デフォルト",
    "Monochrome": "モノクロ",
}

STYLE_MODES = [
    "Default",
    "Pastel",
    "Flat",
    "Plastic",
    "Metallic",
    "Glass",
    "Matte",
]
STYLE_MODE_LABELS = {
    "Default": "デフォルト",
    "Pastel": "パステル",
    "Flat": "フラット",
    "Plastic": "プラスチック",
    "Metallic": "金属",
    "Glass": "ガラス",
    "Matte": "マット",
}
MO_MODES = ["Surface", "Wireframe", "Point cloud"]
MO_MODE_LABELS = {
    "Surface": "等値面",
    "Wireframe": "ワイヤーフレーム",
    "Point cloud": "点クラウド",
}

BOND_ORDER_DISPLAY_MODES = ["Explicit", "Single"]
AUTO_BOND_ORDER_INFERENCE_MODES = ["off", "conservative"]
AUTO_BOND_ORDER_INFERENCE_LABELS = {
    "off": "無効",
    "conservative": "保守的",
}


CAMERA_PROJECTION_MODES = ["Perspective", "Orthographic"]
CAMERA_PROJECTION_LABELS = {
    "Perspective": "透視投影",
    "Orthographic": "平行投影",
}
DEFAULT_MOLECULE_CAMERA_PROJECTION = "Perspective"
DEFAULT_CRYSTAL_CAMERA_PROJECTION = "Orthographic"

VIEW_CAMERA_POLICY_MODES = ["per_file", "shared_zoom", "reset"]
VIEW_CAMERA_POLICY_LABELS = {
    "per_file": "ファイルごとに保存",
    "shared_zoom": "全ファイルでズーム共通",
    "reset": "切替時にデフォルトへ戻す",
}
DEFAULT_VIEW_CAMERA_POLICY = "per_file"

VTK_PREWARM_POLICIES = ["never", "idle", "startup-file-only", "always-after-show"]
VTK_PREWARM_POLICY_LABELS = {
    "never": "自動準備しない",
    "idle": "初回表示後の待機時間に準備",
    "startup-file-only": "起動時ファイルがある場合のみ準備",
    "always-after-show": "初回表示直後に必ず準備",
}
DEFAULT_VTK_PREWARM_POLICY = "startup-file-only"

# Crystal view modes are intentionally kept in the lightweight config module
# so GUI startup can populate menus without importing CIF/packing code.
CRYSTAL_VIEW_LABELS = {
    "asymmetric": "非対称単位",
    "complete_asymmetric_molecules": "非対称単位の分子全体",
    "asu_symmetry": "ASU対称展開",
    "unit_cell": "単位胞内",
    "packing_1x1x1": "Packing 1x1x1",
    "packing_2x2x2": "Packing 2x2x2",
    "packing_3x3x3": "Packing 3x3x3",
    "asu_symmetry_packing_1x1x1": "ASU対称展開 Packing 1x1x1",
    "asu_symmetry_packing_2x2x2": "ASU対称展開 Packing 2x2x2",
    "asu_symmetry_packing_3x3x3": "ASU対称展開 Packing 3x3x3",
}

# Persistent crystal Preferences intentionally use only complete presets that do
# not require an additional custom packing range. Runtime-only custom modes stay
# outside this tuple. Keeping this next to CRYSTAL_VIEW_LABELS gives Preferences,
# the legacy bridge, and scoped settings one lightweight source of truth.
CRYSTAL_PERSISTENT_PACKING_MODES = tuple(CRYSTAL_VIEW_LABELS)

ADP_PROBABILITIES = (10, 30, 50, 70, 90, 95, 99)
ADP_STYLES = ("solid", "wireframe", "translucent", "ortep")
ADP_STYLE_LABELS = {
    "solid": "ソリッド",
    "wireframe": "ワイヤーフレーム",
    "translucent": "半透明",
    "ortep": "ORTEP（クロス線）",
}
ADP_STYLE_ALIASES = {
    "ball": "solid",
    "sphere": "solid",
    "mesh": "wireframe",
    "transparent": "translucent",
    "cross_lines": "ortep",
}

BOND_ORDER_DISPLAY_MODE_LABELS = {
    "Explicit": "結合次数を表示",
    "Single": "すべて単結合",
}

ATOM_LABEL_MODES = ["none", "element", "index", "atomic_number", "charge", "property"]
ATOM_LABEL_MODE_LABELS = {
    "none": "なし",
    "element": "元素",
    "index": "インデックス",
    "atomic_number": "原子番号",
    "charge": "電荷",
    "property": "計算プロパティ",
}

SUPPORTED_STRUCTURE_FILTER = (
    "対応ファイル (*.xyz *.log *.out *.fchk *.fch *.molden *.mold *.cube *.cub *.com *.gjf *.pdb *.mol *.mol2 *.sdf *.cif *.molevia-scene *.molevia-comparison);;"
    "XYZ (*.xyz);;Gaussian/ORCA log/out (*.log *.out);;Gaussian fchk (*.fchk *.fch);;Molden (*.molden *.mold);;Gaussian cube (*.cube *.cub);;Gaussian input (*.com *.gjf);;"
    "PDB (*.pdb);;MOL/SDF (*.mol *.sdf);;MOL2 (*.mol2);;CIF (*.cif);;Molevia結晶シーン (*.molevia-scene);;結晶比較 (*.molevia-comparison);;すべてのファイル (*.*)"
)
CRYSTAL_SCENE_SUFFIX = ".molevia-scene"
CRYSTAL_COMPARISON_SUFFIX = ".molevia-comparison"
CRYSTAL_SCENE_FILTER = "Molevia結晶シーン (*.molevia-scene)"
SAVE_STRUCTURE_FILTER = (
    "XYZ (*.xyz);;Gaussian input (*.com *.gjf);;PDB (*.pdb);;MOL V2000 (*.mol);;SDF (*.sdf);;CIF (*.cif);;すべてのファイル (*.*)"
)

MAX_ATOMS = 50_000
MAX_TUBE_BONDS = 120_000
INTERACTIVE_LOD_LARGE_ATOM_THRESHOLD = 3_000
INTERACTIVE_LOD_LARGE_BOND_THRESHOLD = 3_000
INTERACTIVE_LOD_HUGE_ATOM_THRESHOLD = 12_000
INTERACTIVE_LOD_HUGE_BOND_THRESHOLD = 12_000
INTERACTIVE_BOND_TUBE_LOD_ATOM_THRESHOLD = 3_000
INTERACTIVE_BOND_TUBE_LOD_COUNT_THRESHOLD = 3_000
# Static large-scene LOD is used for heavy crystal/packing views where the first
# visible frame matters more than maximum polygon fidelity.  The user-facing
# visual settings remain unchanged; these values only choose cheaper rendering
# inputs while a large packing scene is active.
LARGE_SCENE_LOD_ATOM_THRESHOLD = 5_000
LARGE_SCENE_LOD_BOND_THRESHOLD = 5_000
LARGE_SCENE_LOD_HUGE_ATOM_THRESHOLD = 10_000
LARGE_SCENE_LOD_HUGE_BOND_THRESHOLD = 10_000
INTERACTIVE_LARGE_BOND_TUBE_SIDES = 6
INTERACTIVE_HUGE_BOND_TUBE_SIDES = 5
INTERACTIVE_GLYPH_THETA_RESOLUTION = 24
INTERACTIVE_GLYPH_PHI_RESOLUTION = 16
INTERACTIVE_LARGE_GLYPH_THETA_RESOLUTION = 12
INTERACTIVE_LARGE_GLYPH_PHI_RESOLUTION = 8
INTERACTIVE_HUGE_GLYPH_THETA_RESOLUTION = 8
INTERACTIVE_HUGE_GLYPH_PHI_RESOLUTION = 6
STATIC_GLYPH_THETA_RESOLUTION = 36
STATIC_GLYPH_PHI_RESOLUTION = 24
EXPORT_GLYPH_THETA_RESOLUTION = 72
EXPORT_GLYPH_PHI_RESOLUTION = 48
EXPORT_IMAGE_SCALE_DEFAULT = 3
EXPORT_IMAGE_SCALE_MAX = 6
STATIC_QUALITY_DELAY_MS = 160

RAY_PICK_RADIUS_FACTOR = 1.00
RAY_PICK_MIN_SCREEN_PIXELS = 4.0
SELECTION_HIGHLIGHT_RADIUS_FACTOR = 1.04
SELECTION_HIGHLIGHT_RADIUS_PAD = 0.02
SELECTION_HIGHLIGHT_OPACITY = 0.75
SELECTION_HIGHLIGHT_COLOR = (0.0, 1.0, 0.20)
MAX_LABEL_ATOMS = 1_000
LABEL_MIN_FONT_SIZE = 4
LABEL_MAX_FONT_SIZE = 28
LABEL_BASE_FONT_SIZE = 14
LABEL_SHRINK_REFERENCE_RADIUS_PX = 10.0
LABEL_FONT_SCALE = 0.95
LABEL_OCCLUSION_EPSILON = 1.0e-4
DEFAULT_ROTATION_SENSITIVITY = 4.0
MIN_CAMERA_DISTANCE_FACTOR = 0.35
MAX_CAMERA_DISTANCE_FACTOR = 35.0
MIN_PARALLEL_SCALE_FACTOR = 0.18
MAX_PARALLEL_SCALE_FACTOR = 18.0
