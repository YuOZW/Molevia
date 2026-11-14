from __future__ import annotations

from molecule_editor.config.constants import (
    ATOM_LABEL_MODES,
    BOND_ORDER_DISPLAY_MODES,
    COLOR_MODES,
    DISPLAY_MODES,
    STYLE_MODES,
)
from molecule_editor.rendering.dirty_refresh import DirtyRefreshFlags


class MoleculeViewVisualModeMixin:
    """Small view-side visual setters with no-op guards."""

    def set_display_mode(self, mode: str) -> None:
        mode = mode if mode in DISPLAY_MODES else DISPLAY_MODES[0]
        if self.display_mode != mode:
            self.display_mode = mode
            self.request_dirty_refresh(DirtyRefreshFlags(topology_dirty=True), source="set_display_mode")

    def set_color_mode(self, mode: str) -> None:
        mode = mode if mode in COLOR_MODES else COLOR_MODES[0]
        if self.color_mode != mode:
            self.color_mode = mode
            self.request_dirty_refresh(DirtyRefreshFlags(color_dirty=True), source="set_color_mode")

    def set_style_mode(self, mode: str) -> None:
        mode = mode if mode in STYLE_MODES else STYLE_MODES[0]
        if self.style_mode != mode:
            self.style_mode = mode
            self.request_dirty_refresh(DirtyRefreshFlags(style_dirty=True, color_dirty=True), source="set_style_mode")

    def set_outline_emphasis_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if self.outline_emphasis_enabled != enabled:
            self.outline_emphasis_enabled = enabled
            self._outline_temporarily_hidden = False
            self.request_dirty_refresh(DirtyRefreshFlags(topology_dirty=True), source="set_outline_emphasis_enabled")

    def set_bond_order_display_mode(self, mode: str) -> None:
        mode = mode if mode in BOND_ORDER_DISPLAY_MODES else BOND_ORDER_DISPLAY_MODES[0]
        if self.bond_order_display_mode != mode:
            self.bond_order_display_mode = mode
            self.request_dirty_refresh(DirtyRefreshFlags(topology_dirty=True), source="set_bond_order_display_mode")

    def set_atom_label_mode(self, mode: str) -> None:
        mode = mode if mode in ATOM_LABEL_MODES else "none"
        if self.atom_label_mode != mode:
            self.atom_label_mode = mode
            self.request_dirty_refresh(DirtyRefreshFlags(label_dirty=True), source="set_atom_label_mode")
