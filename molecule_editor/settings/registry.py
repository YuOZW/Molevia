from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Mapping

from molecule_editor.config.constants import (
    ADP_PROBABILITIES,
    ADP_STYLE_ALIASES,
    ADP_STYLES,
    ATOM_LABEL_MODES,
    AUTO_BOND_ORDER_INFERENCE_MODES,
    BOND_ORDER_DISPLAY_MODES,
    CAMERA_PROJECTION_MODES,
    COLOR_MODES,
    CRYSTAL_VIEW_LABELS,
    DISPLAY_MODES,
    STYLE_MODES,
    VIEW_CAMERA_POLICY_MODES,
)
from molecule_editor.config.constants import DEFAULT_VIEW_CAMERA_POLICY
from molecule_editor.settings.definitions import SettingDefinition, SettingSectionDefinition


def _has_crystal_metadata(molecule: object | None) -> bool:
    metadata = getattr(molecule, "metadata", None)
    if not isinstance(metadata, dict):
        return False
    return bool(metadata.get("crystal_structure") or metadata.get("crystal_view") or metadata.get("crystal_unit_cell"))


def _packing_range(value: object, _molecule: object | None = None):
    if value is None:
        return None
    try:
        ranges = tuple(tuple(int(v) for v in pair) for pair in value)  # type: ignore[arg-type]
    except Exception:
        return None
    if len(ranges) != 3 or any(len(pair) != 2 for pair in ranges):
        return None
    normalized = []
    for start, stop in ranges:
        if stop < start:
            start, stop = stop, start
        normalized.append((int(start), int(stop)))
    return tuple(normalized)


def _clamp_float(default: float, low: float, high: float):
    def _validator(value: object, _molecule: object | None = None) -> float:
        try:
            fvalue = float(value)
        except Exception:
            return float(default)
        if fvalue < low:
            return float(low)
        if fvalue > high:
            return float(high)
        return float(fvalue)

    return _validator


def _clamp_int(default: int, low: int, high: int):
    def _validator(value: object, _molecule: object | None = None) -> int:
        try:
            ivalue = int(value)
        except Exception:
            return int(default)
        return max(int(low), min(int(high), ivalue))

    return _validator


def _element_pattern(value: object, _molecule: object | None = None) -> str:
    text = str(value or "*").strip() or "*"
    if text == "*":
        return "*"
    return text[:3]


def _disorder_assembly_choices(value: object, _molecule: object | None = None) -> dict[str, str]:
    if not isinstance(value, Mapping):
        return {}
    return {str(assembly).strip(): str(group).strip() for assembly, group in value.items() if str(group).strip() not in {"", ".", "?"}}


def _distance_pair_min(value: object, _molecule: object | None = None) -> float:
    try:
        return max(0.0, min(10.0, float(value)))
    except Exception:
        return 0.0


def _distance_pair_max(value: object, _molecule: object | None = None) -> float:
    try:
        return max(0.0, min(10.0, float(value)))
    except Exception:
        return 4.0




def _string_list(value: object, _molecule: object | None = None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        raw_items = value.split(',')
    else:
        try:
            raw_items = list(value)  # type: ignore[arg-type]
        except Exception:
            raw_items = [value]
    out: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        text = str(item or '').strip().strip("'\"")
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
    return out


def _disorder_component(value: object, _molecule: object | None = None) -> str:
    text = str(value or '').strip()
    return text[:128]


def _ellipsoid_style(value: object, _molecule: object | None = None) -> str:
    text = str(value or 'solid').strip().lower()
    text = ADP_STYLE_ALIASES.get(text, text)
    return text if text in ADP_STYLES else 'solid'

def _ellipsoid_probability(value: object, _molecule: object | None = None) -> int:
    try:
        ivalue = int(value)
    except Exception:
        return 50
    return min(ADP_PROBABILITIES, key=lambda candidate: (abs(candidate - ivalue), candidate))


@dataclass
class SettingsRegistry:
    """Central registry for settings that can be scoped."""

    settings: dict[str, SettingDefinition] = field(default_factory=dict)
    sections: dict[str, SettingSectionDefinition] = field(default_factory=dict)

    def register(self, definition: SettingDefinition) -> None:
        if definition.key in self.settings:
            raise KeyError(f"Setting is already registered: {definition.key}")
        self.settings[definition.key] = definition

    def register_section(self, section: SettingSectionDefinition) -> None:
        if section.key in self.sections:
            raise KeyError(f"Setting section is already registered: {section.key}")
        missing = [key for key in section.setting_keys if key not in self.settings]
        if missing:
            raise KeyError(f"Section {section.key!r} references unknown settings: {missing}")
        self.sections[section.key] = section

    def get(self, key: str) -> SettingDefinition:
        return self.settings[key]

    def section(self, key: str) -> SettingSectionDefinition:
        return self.sections[key]

    def keys_for_section(self, section_key: str) -> tuple[str, ...]:
        return self.section(section_key).setting_keys

    def settings_for_section(self, section_key: str) -> tuple[SettingDefinition, ...]:
        return tuple(self.settings[key] for key in self.keys_for_section(section_key))

    def iter_sections(self) -> Iterable[SettingSectionDefinition]:
        return self.sections.values()


def create_default_settings_registry() -> SettingsRegistry:
    registry = SettingsRegistry()

    visual_invalidates = frozenset({"material"})
    registry.register(
        SettingDefinition(
            key="visual.display_mode",
            section="visual",
            label="表示形式",
            persistent_path="visual.display_mode",
            persistent_attr="default_display_mode",
            default_value="Ball-and-stick",
            value_type=str,
            allowed_values=tuple(DISPLAY_MODES),
            invalidates=frozenset({"geometry", "material"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="visual.color_mode",
            section="visual",
            label="カラー",
            persistent_path="visual.color_mode",
            persistent_attr="default_color_mode",
            default_value="Default",
            value_type=str,
            allowed_values=tuple(COLOR_MODES),
            invalidates=visual_invalidates,
        )
    )
    registry.register(
        SettingDefinition(
            key="visual.style_mode",
            section="visual",
            label="スタイル",
            persistent_path="visual.style_mode",
            persistent_attr="default_style_mode",
            default_value="Default",
            value_type=str,
            allowed_values=tuple(STYLE_MODES),
            invalidates=visual_invalidates,
        )
    )
    registry.register(
        SettingDefinition(
            key="visual.bond_order_display_mode",
            section="visual",
            label="結合次数表示",
            persistent_path="visual.bond_order_display_mode",
            persistent_attr="default_bond_order_display_mode",
            default_value="Explicit",
            value_type=str,
            allowed_values=tuple(BOND_ORDER_DISPLAY_MODES),
            invalidates=frozenset({"geometry", "material"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="visual.auto_bond_order_inference",
            section="visual",
            label="結合次数の自動判定",
            persistent_path="visual.auto_bond_order_inference",
            persistent_attr="auto_bond_order_inference",
            default_value="conservative",
            value_type=str,
            allowed_values=tuple(AUTO_BOND_ORDER_INFERENCE_MODES),
            invalidates=frozenset({"geometry"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="visual.atom_label_mode",
            section="visual",
            label="原子ラベル",
            persistent_path="visual.atom_label_mode",
            persistent_attr=None,
            default_value="none",
            value_type=str,
            allowed_values=tuple(ATOM_LABEL_MODES),
            invalidates=frozenset({"label"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="visual.outline_emphasis_enabled",
            section="visual",
            label="輪郭強調",
            persistent_path="visual.outline_emphasis_enabled",
            persistent_attr="default_outline_emphasis_enabled",
            default_value=False,
            value_type=bool,
            invalidates=visual_invalidates,
        )
    )

    registry.register(
        SettingDefinition(
            key="crystal.display_mode",
            section="crystal",
            label="結晶表示モード",
            persistent_path="crystal_display.default_packing_mode",
            persistent_attr="crystal_default_packing_mode",
            default_value="asymmetric",
            value_type=str,
            allowed_values=tuple(CRYSTAL_VIEW_LABELS.keys()) + ("packing_custom", "asu_symmetry_packing_custom"),
            invalidates=frozenset({"crystal_geometry", "camera_plan"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="crystal.packing_range",
            section="crystal",
            label="パッキング範囲",
            persistent_attr=None,
            default_value=None,
            value_type=(tuple, list, type(None)),
            validator=_packing_range,
            invalidates=frozenset({"crystal_geometry", "camera_plan"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="crystal.raw_asu_symmetry_expansion",
            section="crystal",
            label="ASU対称展開",
            persistent_attr=None,
            default_value=False,
            value_type=bool,
            invalidates=frozenset({"crystal_geometry", "camera_plan"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="crystal.molecule_preserving_packing",
            section="crystal",
            label="分子保持パッキング",
            persistent_attr=None,
            default_value=True,
            value_type=bool,
            invalidates=frozenset({"crystal_geometry", "camera_plan"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="crystal.major_occupancy_only",
            section="crystal",
            label="major occupancy のみ",
            persistent_attr=None,
            default_value=False,
            value_type=bool,
            invalidates=frozenset({"crystal_geometry", "camera_plan"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="crystal.min_occupancy_filter",
            section="crystal",
            label="最小 occupancy",
            persistent_attr=None,
            default_value=None,
            value_type=(float, int, type(None)),
            invalidates=frozenset({"crystal_geometry", "camera_plan"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="crystal.disorder_group_filters",
            section="crystal",
            label="disorder group",
            persistent_attr=None,
            default_value=[],
            value_type=(list, tuple, str),
            validator=_string_list,
            invalidates=frozenset({"crystal_geometry", "camera_plan"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="crystal.disorder_assembly_filters",
            section="crystal",
            label="disorder assembly",
            persistent_attr=None,
            default_value=[],
            value_type=(list, tuple, str),
            validator=_string_list,
            invalidates=frozenset({"crystal_geometry", "camera_plan"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="crystal.disorder_assembly_choices",
            section="crystal",
            label="assemblyごとの表示group",
            persistent_attr=None,
            default_value={},
            value_type=dict,
            validator=_disorder_assembly_choices,
            invalidates=frozenset({"crystal_geometry", "camera_plan"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="crystal.disorder_include_ungrouped",
            section="crystal",
            label="group未設定を表示",
            persistent_attr=None,
            default_value=False,
            value_type=bool,
            invalidates=frozenset({"crystal_geometry", "camera_plan"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="crystal.disorder_include_unassembled",
            section="crystal",
            label="assembly未設定を表示",
            persistent_attr=None,
            default_value=False,
            value_type=bool,
            invalidates=frozenset({"crystal_geometry", "camera_plan"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="crystal.show_hidden_disorder_parts",
            section="crystal",
            label="非表示disorder partを記録",
            persistent_attr=None,
            default_value=False,
            value_type=bool,
            invalidates=frozenset({"crystal_geometry", "camera_plan"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="crystal.selected_disorder_component",
            section="crystal",
            label="選択disorder component",
            persistent_attr=None,
            default_value="",
            value_type=str,
            validator=_disorder_component,
            invalidates=frozenset({"crystal_geometry", "camera_plan"}),
        )
    )

    overlay_invalidates = frozenset({"overlay"})
    for key, label, default in (
        ("crystal_overlay.cell_visible", "単位胞枠", True),
        ("crystal_overlay.hbond_visible", "水素結合", False),
        ("crystal_overlay.short_contact_visible", "短接触", False),
        ("crystal_overlay.halogen_visible", "ハロゲン結合", False),
        ("crystal_overlay.pi_visible", "π–π", False),
        ("crystal_overlay.ch_pi_visible", "C-H···π", False),
        ("crystal_overlay.custom_contact_visible", "ユーザー定義contact", False),
        ("crystal_overlay.highlight_contact_visible", "ハイライトcontact", False),
        ("crystal_overlay.ellipsoid_visible", "熱楕円体/ADP", False),
        ("crystal_overlay.miller_plane_visible", "Miller面", False),
        ("crystal_overlay.void_visible", "Void表面", False),
        ("crystal_overlay.polyhedra_enabled", "Polyhedra", False),
        ("crystal_overlay.morphology_visible", "BFDH形態", False),
    ):
        registry.register(
            SettingDefinition(
                key=key,
                section="crystal_overlay",
                label=label,
                persistent_path="crystal_display.show_cell_frame" if key == "crystal_overlay.cell_visible" else None,
                persistent_attr=None,
                default_value=default,
                value_type=bool,
                invalidates=overlay_invalidates,
            )
        )
    registry.register(
        SettingDefinition(
            key="crystal_overlay.ellipsoid_probability",
            section="crystal_overlay",
            label="熱楕円体確率",
            persistent_path="crystal_display.adp_probability",
            persistent_attr=None,
            default_value=50,
            value_type=int,
            allowed_values=ADP_PROBABILITIES,
            validator=_ellipsoid_probability,
            invalidates=overlay_invalidates,
        )
    )
    registry.register(
        SettingDefinition(
            key="crystal_overlay.ellipsoid_style",
            section="crystal_overlay",
            label="熱楕円体スタイル",
            persistent_path="crystal_display.adp_style",
            persistent_attr=None,
            default_value="solid",
            value_type=str,
            allowed_values=ADP_STYLES,
            validator=_ellipsoid_style,
            invalidates=overlay_invalidates,
        )
    )

    analysis_invalidates_xrd = frozenset({"analysis_xrd"})
    analysis_invalidates_void = frozenset({"analysis_void"})
    analysis_invalidates_custom_contact = frozenset({"analysis_custom_contact"})
    analysis_invalidates_interaction_grow = frozenset({"analysis_interaction_grow"})
    for key, label, default, validator, invalidates in (
        ("analysis.xrd_wavelength", "XRD wavelength", 1.5406, _clamp_float(1.5406, 0.2, 5.0), analysis_invalidates_xrd),
        ("analysis.xrd_two_theta_max", "XRD 2θ max", 60.0, _clamp_float(60.0, 5.0, 170.0), analysis_invalidates_xrd),
        ("analysis.xrd_fwhm", "XRD FWHM", 0.15, _clamp_float(0.15, 0.001, 5.0), analysis_invalidates_xrd),
        ("analysis.xrd_peak_label_min_intensity", "XRD peak label minimum intensity", 5.0, _clamp_float(5.0, 0.0, 100.0), analysis_invalidates_xrd),
        ("analysis.xrd_reference_tolerance", "XRD reference match tolerance", 0.15, _clamp_float(0.15, 0.001, 2.0), analysis_invalidates_xrd),
        ("analysis.void_probe_radius", "Void probe radius", 1.2, _clamp_float(1.2, 0.0, 5.0), analysis_invalidates_void),
        ("analysis.void_threshold", "Void threshold", 0.0, _clamp_float(0.0, -5.0, 5.0), analysis_invalidates_void),
        ("analysis.polyhedra_min_distance", "Polyhedra min distance", 1.4, _clamp_float(1.4, 0.0, 20.0), frozenset({"analysis_polyhedra"})),
        ("analysis.polyhedra_max_distance", "Polyhedra max distance", 3.1, _clamp_float(3.1, 0.0, 20.0), frozenset({"analysis_polyhedra"})),
        ("analysis.custom_contact_min", "Custom contact min", 0.0, _distance_pair_min, analysis_invalidates_custom_contact),
        ("analysis.custom_contact_max", "Custom contact max", 4.0, _distance_pair_max, analysis_invalidates_custom_contact),
        ("analysis.interaction_grow_radius", "Contact grow radius", 8.0, _clamp_float(8.0, 1.0, 50.0), analysis_invalidates_interaction_grow),
    ):
        registry.register(
            SettingDefinition(
                key=key,
                section="analysis",
                label=label,
                persistent_path=(
                    "crystal_display.xrd_wavelength" if key == "analysis.xrd_wavelength" else
                    "crystal_display.void_probe_radius" if key == "analysis.void_probe_radius" else None
                ),
                persistent_attr=None,
                default_value=default,
                value_type=float,
                validator=validator,
                invalidates=invalidates,
            )
        )
    for key, label, default in (
        ("analysis.xrd_wavelength_preset", "XRD wavelength preset", "Cu Kα"),
        ("analysis.xrd_reference_pattern", "XRD reference pattern", ""),
        ("analysis.void_surface_style", "Void surface style", "surface"),
        ("analysis.miller_hkl", "Miller plane hkl", "1 0 0"),
        ("analysis.polyhedra_center_elements", "Polyhedra center elements", "*"),
        ("analysis.polyhedra_ligand_elements", "Polyhedra ligand elements", "*"),
    ):
        registry.register(
            SettingDefinition(
                key=key,
                section="analysis",
                label=label,
                persistent_attr=None,
                default_value=default,
                value_type=str,
                invalidates=frozenset({"analysis_xrd"}) if key.startswith("analysis.xrd_") else (frozenset({"analysis_void"}) if key.startswith("analysis.void_") else (frozenset({"analysis_miller"}) if key.startswith("analysis.miller_") else frozenset({"analysis_polyhedra"}))),
            )
        )

    registry.register(
        SettingDefinition(
            key="analysis.void_grid",
            section="analysis",
            label="Void grid",
            persistent_attr=None,
            default_value=28,
            value_type=int,
            validator=_clamp_int(28, 12, 64),
            invalidates=analysis_invalidates_void,
        )
    )
    for key, label, default in (
        ("analysis.custom_contact_element1", "Custom contact element 1", "*"),
        ("analysis.custom_contact_element2", "Custom contact element 2", "*"),
    ):
        registry.register(
            SettingDefinition(
                key=key,
                section="analysis",
                label=label,
                persistent_attr=None,
                default_value=default,
                value_type=str,
                validator=_element_pattern,
                invalidates=analysis_invalidates_custom_contact,
            )
        )
    for key, label, default in (
        ("analysis.custom_contact_include_intra", "Custom contact include intra", False),
        ("analysis.custom_contact_exclude_bonded", "Custom contact exclude bonded", True),
    ):
        registry.register(
            SettingDefinition(
                key=key,
                section="analysis",
                label=label,
                persistent_attr=None,
                default_value=default,
                value_type=bool,
                invalidates=analysis_invalidates_custom_contact,
            )
        )
    registry.register(
        SettingDefinition(
            key="analysis.morphology_max_index",
            section="analysis",
            label="BFDH morphology max hkl index",
            persistent_attr=None,
            default_value=3,
            value_type=int,
            validator=_clamp_int(3, 1, 8),
            invalidates=frozenset({"analysis_morphology"}),
        )
    )

    registry.register(
        SettingDefinition(
            key="analysis.interaction_grow_generations",
            section="analysis",
            label="Contact grow generations",
            persistent_attr=None,
            default_value=1,
            value_type=int,
            validator=_clamp_int(1, 1, 6),
            invalidates=analysis_invalidates_interaction_grow,
        )
    )

    registry.register(
        SettingDefinition(
            key="camera.projection_mode",
            section="camera",
            label="カメラ投影",
            persistent_path="visual.camera_projection_mode",
            persistent_attr="default_camera_projection_mode",
            default_value="Perspective",
            value_type=str,
            allowed_values=tuple(CAMERA_PROJECTION_MODES),
            invalidates=frozenset({"camera_plan"}),
        )
    )
    registry.register(
        SettingDefinition(
            key="camera.view_policy",
            section="camera",
            label="視点方針",
            persistent_path="visual.view_camera_policy",
            persistent_attr="view_camera_policy",
            default_value=DEFAULT_VIEW_CAMERA_POLICY,
            value_type=str,
            allowed_values=tuple(VIEW_CAMERA_POLICY_MODES),
            invalidates=frozenset({"camera_plan"}),
        )
    )

    registry.register_section(
        SettingSectionDefinition(
            key="visual",
            label="表示設定",
            setting_keys=(
                "visual.display_mode",
                "visual.color_mode",
                "visual.style_mode",
                "visual.bond_order_display_mode",
                "visual.auto_bond_order_inference",
                "visual.atom_label_mode",
                "visual.outline_emphasis_enabled",
            ),
        )
    )
    registry.register_section(
        SettingSectionDefinition(
            key="crystal",
            label="結晶表示",
            setting_keys=(
                "crystal.display_mode",
                "crystal.packing_range",
                "crystal.raw_asu_symmetry_expansion",
                "crystal.molecule_preserving_packing",
                "crystal.major_occupancy_only",
                "crystal.min_occupancy_filter",
                "crystal.disorder_group_filters",
                "crystal.disorder_assembly_filters",
                "crystal.disorder_assembly_choices",
                "crystal.disorder_include_ungrouped",
                "crystal.disorder_include_unassembled",
                "crystal.show_hidden_disorder_parts",
                "crystal.selected_disorder_component",
            ),
            enabled_predicate=_has_crystal_metadata,
        )
    )
    registry.register_section(
        SettingSectionDefinition(
            key="crystal_overlay",
            label="結晶オーバーレイ",
            setting_keys=(
                "crystal_overlay.cell_visible",
                "crystal_overlay.hbond_visible",
                "crystal_overlay.short_contact_visible",
                "crystal_overlay.halogen_visible",
                "crystal_overlay.pi_visible",
                "crystal_overlay.ch_pi_visible",
                "crystal_overlay.custom_contact_visible",
                "crystal_overlay.highlight_contact_visible",
                "crystal_overlay.ellipsoid_visible",
                "crystal_overlay.ellipsoid_probability",
                "crystal_overlay.ellipsoid_style",
                "crystal_overlay.miller_plane_visible",
                "crystal_overlay.void_visible",
                "crystal_overlay.polyhedra_enabled",
                "crystal_overlay.morphology_visible",
            ),
            enabled_predicate=_has_crystal_metadata,
        )
    )

    registry.register_section(
        SettingSectionDefinition(
            key="analysis",
            label="解析条件",
            setting_keys=(
                "analysis.xrd_wavelength",
                "analysis.xrd_wavelength_preset",
                "analysis.xrd_two_theta_max",
                "analysis.xrd_fwhm",
                "analysis.xrd_peak_label_min_intensity",
                "analysis.xrd_reference_tolerance",
                "analysis.xrd_reference_pattern",
                "analysis.void_probe_radius",
                "analysis.void_grid",
                "analysis.void_threshold",
                "analysis.void_surface_style",
                "analysis.miller_hkl",
                "analysis.polyhedra_center_elements",
                "analysis.polyhedra_ligand_elements",
                "analysis.polyhedra_min_distance",
                "analysis.polyhedra_max_distance",
                "analysis.morphology_max_index",
                "analysis.custom_contact_element1",
                "analysis.custom_contact_element2",
                "analysis.custom_contact_min",
                "analysis.custom_contact_max",
                "analysis.custom_contact_include_intra",
                "analysis.custom_contact_exclude_bonded",
                "analysis.interaction_grow_radius",
                "analysis.interaction_grow_generations",
            ),
            enabled_predicate=_has_crystal_metadata,
        )
    )


    registry.register_section(
        SettingSectionDefinition(
            key="camera",
            label="カメラ",
            setting_keys=("camera.projection_mode", "camera.view_policy"),
        )
    )
    return registry


DEFAULT_SETTINGS_REGISTRY = create_default_settings_registry()
