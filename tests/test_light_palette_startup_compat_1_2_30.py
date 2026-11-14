from __future__ import annotations

import pytest

pytest.importorskip("PySide6")


def test_light_palette_accepts_minimal_application_double() -> None:
    from molecule_editor.gui.theme import apply_light_application_palette

    class MinimalApp:
        pass

    apply_light_application_palette(MinimalApp())


def test_light_palette_does_not_force_application_style(monkeypatch) -> None:
    from molecule_editor.gui import theme

    calls: list[tuple[str, object]] = []
    sentinel_palette = object()

    class CapableApp:
        def setStyle(self, style: str) -> None:
            calls.append(("style", style))

        def setPalette(self, palette: object) -> None:
            calls.append(("palette", palette))

    monkeypatch.setattr(theme, "light_application_palette", lambda: sentinel_palette)

    theme.apply_light_application_palette(CapableApp())

    assert calls == [("palette", sentinel_palette)]


def test_existing_light_qapplication_palette_is_preserved(monkeypatch) -> None:
    from PySide6 import QtGui
    from molecule_editor.gui import theme

    calls: list[object] = []

    class LightApplicationDouble:
        def palette(self):
            palette = QtGui.QPalette()
            palette.setColor(QtGui.QPalette.ColorRole.Window, QtGui.QColor(245, 245, 245))
            return palette

        def setPalette(self, palette: object) -> None:
            calls.append(palette)

    theme.apply_light_application_palette(LightApplicationDouble())

    assert calls == []
