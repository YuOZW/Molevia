from __future__ import annotations

from typing import Tuple

import molecule_editor.vtk_minimal as vtk

from molecule_editor.config import elements as element_config
from molecule_editor.rendering.lod import glyph_resolution_for_counts
from molecule_editor.core.models import Molecule
from molecule_editor.utils.geometry import clamp


def _apply_style_color_transform(rgb: Tuple[float, float, float], style: str) -> Tuple[float, float, float]:
    if style == "Pastel":
        return tuple(clamp(c * 0.55 + 0.45, 0.0, 1.0) for c in rgb)  # type: ignore[return-value]
    if style == "Glass":
        return (
            clamp(0.60 + 0.40 * rgb[0], 0.0, 1.0),
            clamp(0.72 + 0.28 * rgb[1], 0.0, 1.0),
            clamp(0.82 + 0.18 * rgb[2], 0.0, 1.0),
        )
    if style == "Metallic":
        # Preserve the selected color mode while slightly reducing saturation,
        # because the metallic look is mainly a material property.
        mean = sum(rgb) / 3.0
        return tuple(clamp(mean + (c - mean) * 0.45 + 0.08, 0.0, 1.0) for c in rgb)  # type: ignore[return-value]
    if style == "Plastic":
        return tuple(clamp(c * 1.08 + 0.03, 0.0, 1.0) for c in rgb)  # type: ignore[return-value]
    if style == "Matte":
        # Matte illustration material: keep the CPK hue but slightly lift dark
        # colors so black bonds remain readable on a white background.
        return tuple(clamp(c * 0.88 + 0.08, 0.0, 1.0) for c in rgb)  # type: ignore[return-value]
    return rgb


def atom_color(symbol: str, color_mode: str = "Default", style: str = "Default") -> Tuple[float, float, float]:
    rgb = element_config.ELEMENT_CONFIG.color(symbol, color_mode, style)
    return _apply_style_color_transform(rgb, style)


def atom_color_u8(symbol: str, color_mode: str = "Default", style: str = "Default") -> Tuple[int, int, int]:
    rgb = atom_color(symbol, color_mode, style)
    return tuple(int(clamp(round(c * 255.0), 0, 255)) for c in rgb)  # type: ignore[return-value]


def atom_radius(symbol: str, display_mode: str) -> float:
    if display_mode == "VDW":
        return element_config.ELEMENT_CONFIG.vdw_radius(symbol)
    if display_mode == "CPK":
        return 0.75 * element_config.ELEMENT_CONFIG.vdw_radius(symbol)
    if display_mode == "Line":
        return element_config.ELEMENT_CONFIG.line_radius(symbol)
    return element_config.ELEMENT_CONFIG.ball_and_stick_radius(symbol)


def vtk_color(prop: vtk.vtkProperty, rgb: Tuple[float, float, float]) -> None:
    prop.SetColor(float(rgb[0]), float(rgb[1]), float(rgb[2]))


def reset_material_style_state(
    prop: vtk.vtkProperty,
    actor: vtk.vtkActor | None,
    *,
    ambient: float,
    diffuse: float,
    specular: float,
    specular_power: float,
) -> None:
    """Restore a deterministic opaque material baseline before style overrides.

    VTK actors/properties are reused by dirty-refresh paths.  Style application
    therefore must not rely on constructor defaults: transparency and material
    flags from a previous style (notably Glass) would otherwise survive.
    """
    prop.SetOpacity(1.0)
    if actor is not None and hasattr(actor, "ForceTranslucentOff"):
        actor.ForceTranslucentOff()
    if actor is not None and hasattr(actor, "ForceOpaqueOff"):
        actor.ForceOpaqueOff()
    prop.LightingOn()
    prop.SetInterpolationToPhong()
    prop.SetAmbient(float(ambient))
    prop.SetDiffuse(float(diffuse))
    prop.SetSpecular(float(specular))
    prop.SetSpecularPower(float(specular_power))
    if hasattr(prop, "SetSpecularColor"):
        prop.SetSpecularColor(1.0, 1.0, 1.0)


def apply_atom_material_style(prop: vtk.vtkProperty, actor: vtk.vtkActor | None, style: str) -> None:
    reset_material_style_state(
        prop,
        actor,
        ambient=0.10,
        diffuse=0.78,
        specular=0.30,
        specular_power=32.0,
    )
    if style == "Flat":
        prop.LightingOff()
        prop.SetInterpolationToFlat()
        prop.SetSpecular(0.0)
    elif style == "Pastel":
        prop.LightingOn()
        prop.SetInterpolationToPhong()
        prop.SetAmbient(0.30)
        prop.SetDiffuse(0.68)
        prop.SetSpecular(0.10)
        prop.SetSpecularPower(16.0)
    elif style == "Plastic":
        prop.LightingOn()
        prop.SetInterpolationToPhong()
        prop.SetAmbient(0.10)
        prop.SetDiffuse(0.62)
        prop.SetSpecular(0.78)
        prop.SetSpecularPower(120.0)
        if hasattr(prop, "SetSpecularColor"):
            prop.SetSpecularColor(1.0, 1.0, 1.0)
    elif style == "Metallic":
        prop.LightingOn()
        prop.SetInterpolationToPhong()
        prop.SetAmbient(0.12)
        prop.SetDiffuse(0.32)
        prop.SetSpecular(1.0)
        prop.SetSpecularPower(180.0)
        if hasattr(prop, "SetSpecularColor"):
            prop.SetSpecularColor(1.0, 1.0, 1.0)
    elif style == "Glass":
        prop.LightingOn()
        prop.SetInterpolationToPhong()
        prop.SetAmbient(0.22)
        prop.SetDiffuse(0.30)
        prop.SetSpecular(0.82)
        prop.SetSpecularPower(104.0)
        prop.SetOpacity(0.42)
        if actor is not None and hasattr(actor, "ForceTranslucentOn"):
            actor.ForceTranslucentOn()
    elif style == "Matte":
        prop.LightingOn()
        prop.SetInterpolationToPhong()
        prop.SetAmbient(0.34)
        prop.SetDiffuse(0.60)
        prop.SetSpecular(0.12)
        prop.SetSpecularPower(18.0)
        if hasattr(prop, "SetSpecularColor"):
            prop.SetSpecularColor(1.0, 1.0, 1.0)
    else:
        prop.LightingOn()
        prop.SetInterpolationToPhong()
        prop.SetAmbient(0.10)
        prop.SetDiffuse(0.78)
        prop.SetSpecular(0.30)
        prop.SetSpecularPower(32.0)


def glyph_resolution_for_molecule(mol: Molecule, high_quality: bool) -> Tuple[int, int]:
    return glyph_resolution_for_counts(len(mol.atoms), len(mol.bonds), high_quality)
