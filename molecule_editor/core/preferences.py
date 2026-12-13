from __future__ import annotations

"""Persistent user-preference schema for Molevia.

The schema deliberately contains only long-lived user choices. Session state,
structure-specific overrides, recent-file history, and window geometry live in
separate runtime/UI-state layers.
"""

from dataclasses import asdict, dataclass, field, fields
import json
from pathlib import Path
from typing import Any, Mapping

from molecule_editor.config.constants import (
    ADP_PROBABILITIES,
    ADP_STYLE_ALIASES,
    ADP_STYLES,
    CRYSTAL_PERSISTENT_PACKING_MODES,
    DEFAULT_VTK_PREWARM_POLICY,
    VTK_PREWARM_POLICIES,
)

PREFERENCES_SCHEMA_VERSION = 3
PREFERENCES_EXPORT_FORMAT = "molevia-preferences"


@dataclass(frozen=True)
class GeneralPreferences:
    vtk_prewarm_policy: str = DEFAULT_VTK_PREWARM_POLICY
    remember_workspace_mode: bool = True
    remember_window_layout: bool = True


@dataclass(frozen=True)
class FileLoadingPreferences:
    read_intermediate_geometries: bool = True
    infer_weak_bonds: bool = True
    keep_pdb_residue_info: bool = True
    keep_sdf_properties: bool = True
    cif_disorder_mode: str = "major"


@dataclass(frozen=True)
class VisualPreferences:
    display_mode: str = "Ball-and-stick"
    color_mode: str = "Default"
    style_mode: str = "Default"
    bond_order_display_mode: str = "Explicit"
    auto_bond_order_inference: str = "conservative"
    camera_projection_mode: str = "Perspective"
    outline_emphasis_enabled: bool = False
    view_camera_policy: str = "per_file"
    rotation_sensitivity: float = 4.0
    rotation_mouse_button: str = "right"
    wheel_zoom_factor: float = 1.055
    atom_label_mode: str = "none"
    visual_preset: str = "gaussview"


@dataclass(frozen=True)
class BuilderPreferences:
    template_path: str = ""
    element_config_path: str = ""
    quick_clean_refinement: str = "uff"


@dataclass(frozen=True)
class CrystalDisplayPreferences:
    default_packing_mode: str = "asymmetric"
    show_cell_frame: bool = True
    color_by_molecule: bool = False
    occupancy_threshold: float = 0.5
    adp_probability: int = 50
    adp_style: str = "solid"
    void_probe_radius: float = 1.2
    xrd_wavelength: float = 1.5406
    interaction_dock_visible: bool = False
    interaction_dock_area: str = "right"
    interaction_dock_width: int = 420
    interaction_dock_preset: str = "all_inter"
    interaction_dock_show_labels: bool = True


@dataclass(frozen=True)
class VisualOutputPreferences:
    startup_visual_preset: str = "gaussview"
    image_scale: int = 3
    transparent_background: bool = False
    rotation_frame_count: int = 36
    rotation_prefix: str = "frame"


@dataclass(frozen=True)
class ShortcutPreferences:
    overrides: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ProgramPathPreferences:
    gaussian_command: str = ""
    formchk_command: str = "formchk"
    cubegen_command: str = "cubegen"
    xtb_command: str = "xtb"
    psi4_command: str = "psi4"
    lammps_command: str = "lmp"


@dataclass(frozen=True)
class RemoteDefaultPreferences:
    profile_id: str = ""
    scheduler: str = "slurm"
    queue: str = ""
    walltime: str = "01:00:00"
    ncores: int = 4
    memory: str = "8GB"


@dataclass(frozen=True)
class VolumeDefaultPreferences:
    grid_spacing: float = 0.20
    isovalue: float = 0.02
    memory_warning_mib: int = 512
    prefer_program_esp_cube: bool = True


@dataclass(frozen=True)
class DockLayoutPreferences:
    """Deprecated schema placeholder retained for v1/v2/v3 file compatibility.

    Concrete workspace, dock, splitter and geometry values belong to UIState.
    The long-lived remember-* choices live in GeneralPreferences. Unknown legacy
    fields under ``dock_layout`` are therefore intentionally ignored.
    """

    pass


@dataclass(frozen=True)
class AdvancedPreferences:
    volume_memory_warning_mib: int = 512


@dataclass(frozen=True)
class MoleviaPreferences:
    schema_version: int = PREFERENCES_SCHEMA_VERSION
    general: GeneralPreferences = field(default_factory=GeneralPreferences)
    file_loading: FileLoadingPreferences = field(default_factory=FileLoadingPreferences)
    visual: VisualPreferences = field(default_factory=VisualPreferences)
    builder: BuilderPreferences = field(default_factory=BuilderPreferences)
    crystal_display: CrystalDisplayPreferences = field(default_factory=CrystalDisplayPreferences)
    visual_output: VisualOutputPreferences = field(default_factory=VisualOutputPreferences)
    shortcuts: ShortcutPreferences = field(default_factory=ShortcutPreferences)
    program_paths: ProgramPathPreferences = field(default_factory=ProgramPathPreferences)
    remote_defaults: RemoteDefaultPreferences = field(default_factory=RemoteDefaultPreferences)
    volume_defaults: VolumeDefaultPreferences = field(default_factory=VolumeDefaultPreferences)
    dock_layout: DockLayoutPreferences = field(default_factory=DockLayoutPreferences)
    advanced: AdvancedPreferences = field(default_factory=AdvancedPreferences)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> "MoleviaPreferences":
        migrated = migrate_preferences_dict(dict(data or {}))
        return cls(
            schema_version=PREFERENCES_SCHEMA_VERSION,
            general=_construct(GeneralPreferences, migrated.get("general", {})),
            file_loading=_construct(FileLoadingPreferences, migrated.get("file_loading", {})),
            visual=_construct(VisualPreferences, migrated.get("visual", {})),
            builder=_construct(BuilderPreferences, migrated.get("builder", {})),
            crystal_display=_construct(CrystalDisplayPreferences, migrated.get("crystal_display", {})),
            visual_output=_construct(VisualOutputPreferences, migrated.get("visual_output", {})),
            shortcuts=_construct(ShortcutPreferences, migrated.get("shortcuts", {})),
            program_paths=_construct(ProgramPathPreferences, migrated.get("program_paths", {})),
            remote_defaults=_construct(RemoteDefaultPreferences, migrated.get("remote_defaults", {})),
            volume_defaults=_construct(VolumeDefaultPreferences, migrated.get("volume_defaults", {})),
            dock_layout=_construct(DockLayoutPreferences, migrated.get("dock_layout", {})),
            advanced=_construct(AdvancedPreferences, migrated.get("advanced", {})),
        ).normalized()

    def normalized(self) -> "MoleviaPreferences":
        """Return values clamped to safe user-facing ranges."""

        prewarm = str(self.general.vtk_prewarm_policy)
        general = GeneralPreferences(
            vtk_prewarm_policy=prewarm if prewarm in VTK_PREWARM_POLICIES else DEFAULT_VTK_PREWARM_POLICY,
            remember_workspace_mode=bool(self.general.remember_workspace_mode),
            remember_window_layout=bool(self.general.remember_window_layout),
        )
        file_loading = FileLoadingPreferences(
            read_intermediate_geometries=bool(self.file_loading.read_intermediate_geometries),
            infer_weak_bonds=bool(self.file_loading.infer_weak_bonds),
            keep_pdb_residue_info=bool(self.file_loading.keep_pdb_residue_info),
            keep_sdf_properties=bool(self.file_loading.keep_sdf_properties),
            cif_disorder_mode=str(self.file_loading.cif_disorder_mode) if str(self.file_loading.cif_disorder_mode) in {"major", "all"} else "major",
        )
        builder = BuilderPreferences(
            template_path=str(self.builder.template_path or "").strip(),
            element_config_path=str(self.builder.element_config_path or "").strip(),
            quick_clean_refinement=str(self.builder.quick_clean_refinement) if str(self.builder.quick_clean_refinement) in {"builtin", "uff", "mmff"} else "uff",
        )
        v = self.visual
        visual = VisualPreferences(
            display_mode=str(v.display_mode or "Ball-and-stick"),
            color_mode=str(v.color_mode or "Default"),
            style_mode=str(v.style_mode or "Default"),
            bond_order_display_mode=str(v.bond_order_display_mode or "Explicit"),
            auto_bond_order_inference=str(v.auto_bond_order_inference or "conservative"),
            camera_projection_mode=str(v.camera_projection_mode or "Perspective"),
            outline_emphasis_enabled=bool(v.outline_emphasis_enabled),
            view_camera_policy=str(v.view_camera_policy or "per_file"),
            rotation_sensitivity=_clamp_float(v.rotation_sensitivity, 0.1, 10.0, 4.0),
            rotation_mouse_button=str(v.rotation_mouse_button or "right").lower() if str(v.rotation_mouse_button or "right").lower() in {"left", "right"} else "right",
            wheel_zoom_factor=_clamp_float(v.wheel_zoom_factor, 1.005, 2.0, 1.055),
            atom_label_mode=str(v.atom_label_mode or "none"),
            visual_preset=str(v.visual_preset or "gaussview"),
        )
        c = self.crystal_display
        packing_mode = str(c.default_packing_mode or "asymmetric")
        if packing_mode not in CRYSTAL_PERSISTENT_PACKING_MODES:
            packing_mode = "asymmetric"
        try:
            raw_adp_probability = int(c.adp_probability)
        except (TypeError, ValueError):
            raw_adp_probability = 50
        adp_probability = min(
            ADP_PROBABILITIES,
            key=lambda candidate: (abs(candidate - raw_adp_probability), candidate),
        )
        adp_style = str(c.adp_style or "solid").strip().lower()
        adp_style = ADP_STYLE_ALIASES.get(adp_style, adp_style)
        if adp_style not in ADP_STYLES:
            adp_style = "solid"
        crystal = CrystalDisplayPreferences(
            default_packing_mode=packing_mode,
            show_cell_frame=bool(c.show_cell_frame),
            color_by_molecule=bool(c.color_by_molecule),
            occupancy_threshold=_clamp_float(c.occupancy_threshold, 0.0, 1.0, 0.5),
            adp_probability=adp_probability,
            adp_style=adp_style,
            void_probe_radius=_clamp_float(c.void_probe_radius, 0.01, 20.0, 1.2),
            xrd_wavelength=_clamp_float(c.xrd_wavelength, 0.01, 20.0, 1.5406),
            interaction_dock_visible=bool(c.interaction_dock_visible),
            interaction_dock_area=str(c.interaction_dock_area or "right"),
            interaction_dock_width=int(_clamp_float(c.interaction_dock_width, 180, 1400, 420)),
            interaction_dock_preset=str(c.interaction_dock_preset or "all_inter"),
            interaction_dock_show_labels=bool(c.interaction_dock_show_labels),
        )
        o = self.visual_output
        output = VisualOutputPreferences(
            startup_visual_preset=str(o.startup_visual_preset or "gaussview"),
            image_scale=int(_clamp_float(o.image_scale, 1, 6, 3)),
            transparent_background=bool(o.transparent_background),
            rotation_frame_count=int(_clamp_float(o.rotation_frame_count, 2, 720, 36)),
            rotation_prefix=str(o.rotation_prefix or "frame").strip() or "frame",
        )
        r = self.remote_defaults
        remote = RemoteDefaultPreferences(
            profile_id=str(r.profile_id or ""), scheduler=str(r.scheduler or "slurm"), queue=str(r.queue or ""),
            walltime=str(r.walltime or "01:00:00"), ncores=int(_clamp_float(r.ncores, 1, 4096, 4)), memory=str(r.memory or "8GB"),
        )
        vol = self.volume_defaults
        volume = VolumeDefaultPreferences(
            grid_spacing=_clamp_float(vol.grid_spacing, 0.02, 5.0, 0.20),
            isovalue=_clamp_float(vol.isovalue, 1e-6, 1e6, 0.02),
            memory_warning_mib=int(_clamp_float(vol.memory_warning_mib, 64, 1048576, 512)),
            prefer_program_esp_cube=bool(vol.prefer_program_esp_cube),
        )
        # Advanced keeps a compatibility mirror of the user-facing volume
        # warning value; VolumeDefaultPreferences is the canonical value.
        advanced = AdvancedPreferences(volume_memory_warning_mib=volume.memory_warning_mib)
        shortcuts = ShortcutPreferences(overrides={str(k): str(v) for k, v in dict(self.shortcuts.overrides or {}).items()})
        return MoleviaPreferences(
            schema_version=PREFERENCES_SCHEMA_VERSION, general=general, file_loading=file_loading, visual=visual,
            builder=builder, crystal_display=crystal, visual_output=output, shortcuts=shortcuts,
            program_paths=self.program_paths, remote_defaults=remote, volume_defaults=volume,
            dock_layout=self.dock_layout, advanced=advanced,
        )


def migrate_preferences_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Return a non-mutating preference mapping upgraded to schema v3."""

    if not isinstance(data, dict):
        return {"schema_version": PREFERENCES_SCHEMA_VERSION}
    migrated = dict(data)
    try:
        version = int(migrated.get("schema_version", 1))
    except Exception:
        version = 1
    if version < 2:
        visual_output = dict(migrated.get("visual_output", {})) if isinstance(migrated.get("visual_output"), dict) else {}
        if "image_scale" not in visual_output and "high_quality_image_scale" in migrated:
            visual_output["image_scale"] = migrated.get("high_quality_image_scale")
        migrated["visual_output"] = visual_output
        for key in ("program_paths", "remote_defaults", "volume_defaults", "dock_layout"):
            migrated.setdefault(key, {})
    if version < 3:
        # schema v1/v2 used a small flat compatibility layer for view defaults.
        visual = dict(migrated.get("visual", {})) if isinstance(migrated.get("visual"), dict) else {}
        mapping = {
            "default_display_mode": "display_mode", "default_color_mode": "color_mode", "default_style_mode": "style_mode",
            "default_bond_order_display_mode": "bond_order_display_mode", "auto_bond_order_inference": "auto_bond_order_inference",
            "default_camera_projection_mode": "camera_projection_mode", "default_outline_emphasis_enabled": "outline_emphasis_enabled",
            "view_camera_policy": "view_camera_policy", "rotation_sensitivity": "rotation_sensitivity", "rotation_mouse_button": "rotation_mouse_button",
            "default_visual_preset": "visual_preset",
        }
        for source, target in mapping.items():
            if target not in visual and source in migrated:
                visual[target] = migrated[source]
        migrated["visual"] = visual
        general = dict(migrated.get("general", {})) if isinstance(migrated.get("general"), dict) else {}
        if "vtk_prewarm_policy" in migrated and "vtk_prewarm_policy" not in general:
            general["vtk_prewarm_policy"] = migrated["vtk_prewarm_policy"]
        migrated["general"] = general
        builder = dict(migrated.get("builder", {})) if isinstance(migrated.get("builder"), dict) else {}
        if "builder_template_path" in migrated and "template_path" not in builder:
            builder["template_path"] = migrated["builder_template_path"]
        migrated["builder"] = builder
        crystal = dict(migrated.get("crystal_display", {})) if isinstance(migrated.get("crystal_display"), dict) else {}
        if "crystal_default_packing_mode" in migrated and "default_packing_mode" not in crystal:
            crystal["default_packing_mode"] = migrated["crystal_default_packing_mode"]
        migrated["crystal_display"] = crystal
        output = dict(migrated.get("visual_output", {})) if isinstance(migrated.get("visual_output"), dict) else {}
        if "high_quality_image_scale" in migrated and "image_scale" not in output:
            output["image_scale"] = migrated["high_quality_image_scale"]
        migrated["visual_output"] = output
        migrated.setdefault("advanced", {})
    migrated["schema_version"] = PREFERENCES_SCHEMA_VERSION
    return migrated


def _construct(cls: type, value: object):
    return cls(**_known_fields(cls, value))


def _known_fields(cls: type, value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        return {}
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in value.items() if k in names}


def _clamp_float(value: object, minimum: float, maximum: float, default: float) -> float:
    try:
        result = float(value)
    except Exception:
        result = float(default)
    if result != result:  # NaN
        result = float(default)
    return max(float(minimum), min(float(result), float(maximum)))


def load_preferences(path: Path) -> MoleviaPreferences:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return MoleviaPreferences.from_dict(data)
    except FileNotFoundError:
        return MoleviaPreferences()
    except Exception:
        return MoleviaPreferences()
    return MoleviaPreferences()


def save_preferences(path: Path, preferences: MoleviaPreferences) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(preferences.normalized().to_dict(), ensure_ascii=False, indent=2) + "\n"
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(payload, encoding="utf-8")
    temporary.replace(path)
