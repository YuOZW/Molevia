# Molevia icon assets

Molevia uses a single light appearance. Dark-mode icon switching has been removed.

## Application and action icons

- `molecule_editor/assets/molevia_icon_light_noframe.ico`: application/window icon.
- `molecule_editor/assets/icons/light/...`: SVG icons used by menus, toolbars, and dialogs.
- `molecule_editor/assets/icons/common/...`: optional theme-independent fallback assets.

Register action icons in `molecule_editor/gui/icon_registry.py`. Each registered icon
must have one SVG under `assets/icons/light/<category>/<icon_id>.svg`.

The `dark` argument accepted by `icon_path()` is retained only for source
compatibility and resolves to the same light asset.

## Structure builder icons

Structure-builder candidates use SVG files exclusively:

- `molecule_editor/assets/builder/geometry_*.svg`
- `molecule_editor/assets/builder/fg_*.svg`

`builder_elements.json` and `functional_groups.json` must reference these SVG
files directly. Do not add rasterized PNG duplicates. `QIcon` renders each SVG
at the requested size and device pixel ratio.

## Catalogue preview

The maintained icon catalogue image is [`docs/assets/icon_catalog.png`](../assets/icon_catalog.png).
