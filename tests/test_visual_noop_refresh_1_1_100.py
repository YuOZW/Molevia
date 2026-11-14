from __future__ import annotations

from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def test_visual_label_setting_source_uses_difference_guard() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "main_window_visual_settings.py").read_text(encoding="utf-8")

    assert 'elif key == "visual.atom_label_mode":' in source
    assert 'getattr(self.view, "atom_label_mode", None) != mode' in source
    assert 'self.view.set_atom_label_mode(mode)' in source


def test_molecule_view_visual_setters_source_use_noop_guards() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "molecule_view_visual_modes.py").read_text(encoding="utf-8")

    assert 'if self.atom_label_mode != mode:' in source
    assert 'if self.display_mode != mode:' in source
    assert 'if self.color_mode != mode:' in source
    assert 'if self.style_mode != mode:' in source
    assert 'if self.bond_order_display_mode != mode:' in source
    assert 'if self.outline_emphasis_enabled != enabled:' in source


def test_refresh_labels_source_skips_empty_none_render() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "molecule_view_labels_export.py").read_text(encoding="utf-8")

    assert 'atom_label_mode=atom_label_mode' in source
    assert '== "none" and not has_existing_labels' in source
    assert 'if has_existing_labels or self.label_items:' in source


def test_apply_visual_setting_same_label_mode_does_not_refresh_view() -> None:
    pytest.importorskip("PySide6")

    from molecule_editor.gui.main_window_visual_settings import MainWindowVisualSettingsMixin

    class DummyStatusBar:
        def __init__(self) -> None:
            self.messages: list[str] = []

        def showMessage(self, message: str, timeout: int = 0) -> None:  # noqa: N802
            self.messages.append(message)

    class DummyView:
        def __init__(self) -> None:
            self.atom_label_mode = "none"
            self.molecule = None
            self.calls: list[str] = []

        def set_atom_label_mode(self, mode: str) -> None:
            self.calls.append(mode)
            self.atom_label_mode = mode

    class DummyWindow(MainWindowVisualSettingsMixin):
        def __init__(self) -> None:
            self.view = DummyView()
            self.synced_combos: list[tuple[str, str]] = []
            self.synced_groups: list[tuple[str, str]] = []
            self._status_bar = DummyStatusBar()

        def _sync_combo_to_value(self, name: str, value: str) -> None:
            self.synced_combos.append((name, value))

        def _sync_action_group_to_value(self, name: str, value: str) -> None:
            self.synced_groups.append((name, value))

        def statusBar(self) -> DummyStatusBar:  # noqa: N802
            return self._status_bar

    win = DummyWindow()
    win._apply_visual_setting_to_view("visual.atom_label_mode", "none")

    assert win.view.calls == []
    assert ("label_combo", "none") in win.synced_combos
    assert ("label_group", "none") in win.synced_groups

    win._apply_visual_setting_to_view("visual.atom_label_mode", "element")
    assert win.view.calls == ["element"]
    assert win.view.atom_label_mode == "element"


def test_refresh_labels_none_without_existing_labels_does_not_render() -> None:
    pytest.importorskip("PySide6")

    from molecule_editor.gui.molecule_view_labels_export import LabelExportMixin

    class DummyView(LabelExportMixin):
        def __init__(self) -> None:
            self.atom_label_mode = "none"
            self.label_items: list[object] = []
            self.removed: list[object] = []
            self.render_count = 0
            self.build_count = 0

        def _remove_actors(self, actors):  # noqa: ANN001
            self.removed.extend(list(actors))

        def _build_labels(self) -> None:
            self.build_count += 1

        def _render(self) -> None:
            self.render_count += 1

    view = DummyView()
    view.refresh_labels()

    assert view.build_count == 0
    assert view.render_count == 0
    assert view.removed == []
