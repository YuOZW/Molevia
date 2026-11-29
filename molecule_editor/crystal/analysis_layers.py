"""Saved analysis layers shared by single-view and comparison figures."""

from collections.abc import Mapping
from math import isfinite


ANALYSIS_LAYERS_KEY = "crystal_analysis_layers"
ENERGY_UNIT = "kJ/mol"


def analysis_layers(molecule, kind=None):
    layers = getattr(molecule, "metadata", {}).get(ANALYSIS_LAYERS_KEY, ())
    return tuple(layer for layer in layers if kind is None or layer["kind"] == kind)


def validate_analysis_layers(layers, molecule):
    if not isinstance(layers, list):
        raise ValueError("結晶解析レイヤーの一覧を読み取れません。")
    identifiers = set()
    for layer in layers:
        if not isinstance(layer, dict) or not isinstance(layer.get("id"), str) or layer["id"] in identifiers:
            raise ValueError("結晶解析レイヤーの識別子が正しくありません。")
        identifiers.add(layer["id"])
        if layer.get("kind") == "energy_framework":
            from molecule_editor.crystal.energy_framework import validate_energy_framework

            validate_energy_framework(layer, molecule=molecule)
        elif layer.get("kind") == "void_channel":
            from molecule_editor.crystal.void_channels import validate_void_channels

            validate_void_channels(layer, molecule=molecule)
        elif layer.get("kind") == "coordination":
            from molecule_editor.crystal.coordination import validate_coordination

            validate_coordination(layer, molecule=molecule)
        else:
            raise ValueError("結晶解析レイヤーの種類に対応していません。")


def analysis_source_issues(layers, molecule, base_path):
    from molecule_editor.crystal.energy_framework import energy_framework_issues

    return [{**issue, "layer_id": layer["id"], "layer_name": layer["name"]}
            for layer in layers if layer["kind"] == "energy_framework"
            for issue in energy_framework_issues(layer, molecule, base_path=base_path)]


def energy_scale_key(layer):
    return f'{layer["settings"]["component"]} [{ENERGY_UNIT}]'


def shared_energy_scales(molecules):
    groups = {}
    for index, molecule in enumerate(molecules):
        for layer in analysis_layers(molecule, "energy_framework"):
            settings = layer["settings"]
            if settings["visible"]:
                groups.setdefault(energy_scale_key(layer), []).append((index, settings["radius_scale"]))
    return {key: min(scale for _, scale in members) for key, members in groups.items()
            if len({index for index, _ in members}) > 1}


def validate_energy_scales(scales):
    if not isinstance(scales, Mapping) or any(
        not isinstance(key, str) or type(scale) not in (int, float) or not isfinite(scale) or scale <= 0
        for key, scale in scales.items()
    ):
        raise ValueError("エネルギーの共通円柱尺度を読み取れません。")
    return dict(scales)


def energy_display_settings(layer, scales):
    settings = dict(layer["settings"])
    settings["radius_scale"] = scales.get(energy_scale_key(layer), settings["radius_scale"])
    return settings


def energy_scale_description(layer, scales=None):
    settings = energy_display_settings(layer, scales or {})
    shared = "共通" if energy_scale_key(layer) in (scales or {}) else "個別"
    return (f'{layer["name"]} · {energy_scale_key(layer)} · {shared}半径 {settings["radius_scale"]:g} Å/(kJ/mol)'
            f' × |E| · 表示閾値 {settings["threshold"]:g} kJ/mol')


def describe_analysis_layers(molecule, scales=None):
    descriptions = []
    for layer in analysis_layers(molecule):
        if not layer["settings"]["visible"]:
            continue
        if layer["kind"] == "energy_framework":
            descriptions.append(
                f'{energy_scale_description(layer, scales)}。青は負、赤は正、金は選択。'
                f'{layer["model"]}、{layer["software"]} {layer["software_version"]}、'
                f'元単位 {layer["source_energy_unit"]}、符号 {layer["source_sign_convention"]}、'
                f'出典 {layer["provenance"]}、SHA-256 {layer["source"]["sha256"]}。'
            )
        elif layer["kind"] == "void_channel":
            settings = layer["settings"]
            selected = settings["selected_component"]
            selection = "全成分" if selected is None else f"成分 {selected}"
            description = (f'{void_description(layer)}。{selection}を表示。'
                           f'原子半径 {settings["vdw_radii"]["source"]}、占有率 {settings["occupancy"]}、'
                           f'disorder {settings["disorder"]}、水素 {settings["hydrogen"]}、'
                           f'除外サイト {settings["excluded_site_indices"]}、'
                           f'セル体積 {layer["cell_volume"]:.6g} Å³、CIF SHA-256 {layer["target"]["source_sha256"]}。')
            descriptions.append(description)
        elif layer["kind"] == "coordination":
            settings = layer["settings"]
            reasons = sorted({reason for center in layer["centers"] for ligand in center["ligands"]
                              for reason in ligand["evidence"]})
            cutoff = settings.get("geometric_cutoff")
            candidates = f"距離候補上限 {cutoff:g} Å" if cutoff is not None else "距離候補なし"
            descriptions.append(
                f'{coordination_description(layer)}。結合根拠 {", ".join(reasons) or "なし"}、'
                f'{candidates}、網目表示範囲 {settings["expansion_cells"]}、'
                f'CIF SHA-256 {layer["target"]["source_sha256"]}。'
            )
    return descriptions


def void_description(layer):
    settings = layer["settings"]
    selected = settings["selected_component"]
    detail = ""
    if selected is not None:
        item = next(component for component in layer["components"] if component["id"] == selected)
        detail = (f' · 成分 {selected} {item["volume"]:.5g} Å³ · {item["dimension"]}次元'
                  f' · 方向 {direction_text(item["directions"])}')
    return (f'プローブ中心空隙 {layer["void_fraction"]:.3%} · プローブ {settings["probe_radius"]:g} Å'
            f' · {settings["grid_resolution"]}³ · {len(layer["components"])}成分{detail}')


def direction_text(directions):
    return " ".join(f'[{",".join(map(str, vector))}]' for vector in directions) or "なし"


def coordination_description(layer):
    local = " / ".join(f'{center["geometry"]} CN={center["coordination_number"]}' for center in layer["centers"])
    components = layer["network"]["components"]
    dimension = max((component["dimension"] for component in components), default=0)
    directions = direction_text([direction for component in components for direction in component["directions"]])
    topology = "有限クラスタ" if dimension == 0 else f"{dimension}次元周期網目 {directions}"
    return f'配位多面体 {local} · {topology}'
