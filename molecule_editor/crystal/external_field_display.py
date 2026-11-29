"""Physical color ranges and legends shared by crystal views and figure exports."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import json
from math import isfinite

from molecule_editor.rendering.surface_colormap import (
    SurfaceColorMapSettings,
    SurfaceColorRange,
    map_scalar_to_rgba,
)


FIELD_METADATA_KEY = "crystal_external_fields"
DNORM_LABEL = "d_norm [dimensionless]"


def crystal_fields(molecule):
    return getattr(molecule, "metadata", {}).get(FIELD_METADATA_KEY, ())


def verified_hirshfeld(layer):
    analysis = layer.get("hirshfeld") or {}
    return analysis if analysis.get("status") == "verified" else None


def field_scale_key(layer):
    analysis = verified_hirshfeld(layer)
    if analysis is not None:
        manifest = analysis["manifest"]
        radii = {element: float(radius) for element, radius in manifest["vdw_radii"]["values"].items()}
        definition = (manifest["definition"], manifest["isovalue"], radii)
        digest = sha256(json.dumps(definition, sort_keys=True).encode()).hexdigest()
        return f"{DNORM_LABEL} {digest}"
    quantity, unit = layer.get("quantity"), layer.get("scalar_unit")
    if quantity not in (None, "", "unknown", "unspecified") and unit not in (None, "", "unknown", "unspecified"):
        return f"{quantity} [{unit}]"
    return None


def field_quantity_label(layer):
    if verified_hirshfeld(layer) is not None:
        return DNORM_LABEL
    return field_scale_key(layer) or f"{layer.get('quantity') or 'unknown'} [{layer.get('scalar_unit') or 'unknown'}]"


def field_range(layer):
    analysis = verified_hirshfeld(layer)
    if analysis is not None:
        return analysis["display_range"]
    display = layer["display"]
    surface = layer.get("surface") or {}
    if (display.get("color_mode") == "solid" or not surface.get("triangles")
            or layer.get("scalar_data_available") is False
            or not surface.get("scalars") and display.get("isovalue") is None):
        return None
    return display.get("scalar_range")


def field_rgb(layer):
    return tuple(component / 255 for component in layer["display"]["color"])


def shared_field_ranges(panel_molecules):
    ranges = {}
    for index, molecule in enumerate(panel_molecules):
        for layer in crystal_fields(molecule):
            key, bounds = field_scale_key(layer), field_range(layer)
            if key and bounds and layer["display"].get("visible", True):
                ranges.setdefault(key, []).append((index, bounds))
    return {
        key: (min(bounds[0] for _, bounds in entries), max(bounds[1] for _, bounds in entries))
        for key, entries in ranges.items() if len({index for index, _ in entries}) >= 2
    }


def validate_shared_field_ranges(ranges):
    if not isinstance(ranges, Mapping):
        raise ValueError("外部場の共通値範囲を読み取れません。")
    out = {}
    for key, bounds in ranges.items():
        if (not isinstance(key, str) or not isinstance(bounds, (tuple, list)) or len(bounds) != 2
                or not all(type(bound) in (float, int) and isfinite(bound) for bound in bounds)
                or bounds[0] >= bounds[1]):
            raise ValueError("外部場の共通値範囲を読み取れません。")
        out[key] = tuple(bounds)
    return out


@dataclass(frozen=True)
class FieldLegend:
    title: str
    scale: SurfaceColorMapSettings
    shared_key: str | None = None


def shared_field_legend(key, bounds, title=None):
    low, high = bounds
    center = 0.0 if low < 0 < high else low / 2 + high / 2
    palette = {}
    if key.startswith(DNORM_LABEL):
        palette = {"negative_color": (.86, .10, .13, 1), "positive_color": (.13, .29, .78, 1)}
        title = title or DNORM_LABEL
        center = 0.0
    return FieldLegend(title or key, SurfaceColorMapSettings(SurfaceColorRange(low, high, center), **palette), key)


def field_legend(layer, shared_ranges):
    key = field_scale_key(layer)
    if key in shared_ranges and field_range(layer) is not None:
        return shared_field_legend(key, shared_ranges[key])
    bounds = field_range(layer)
    if bounds is None:
        return None
    title = f"{layer['name']} · {field_quantity_label(layer)}"
    if verified_hirshfeld(layer) is not None:
        return FieldLegend(title, shared_field_legend(key, bounds).scale)
    local = shared_field_legend(title, bounds)
    color = field_rgb(layer) + (1.0,)
    return FieldLegend(title, SurfaceColorMapSettings(local.scale.range, positive_color=color))


def field_color(value, legend):
    return map_scalar_to_rgba(value, legend.scale)


def shared_field_legends(molecules, titles, ranges):
    entries = {key: [] for key in ranges}
    enabled = set()
    for molecule, title in zip(molecules, titles, strict=True):
        for layer in crystal_fields(molecule):
            key = field_scale_key(layer)
            if key in entries and field_range(layer) and layer["display"].get("visible", True):
                entries[key].append(f"{title} · {layer['name']}")
                if layer["display"].get("colorbar"):
                    enabled.add(key)
    return [shared_field_legend(key, ranges[key], f"{DNORM_LABEL if key.startswith(DNORM_LABEL) else key} — {', '.join(names)}")
            for key, names in entries.items() if key in enabled]
