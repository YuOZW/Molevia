from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_light_appearance_does_not_force_fusion_style() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "theme.py").read_text(encoding="utf-8")
    assert 'set_style("Fusion")' not in source
    assert 'setStyle("Fusion")' not in source


def test_native_light_palette_is_preserved_and_dark_palette_is_corrected() -> None:
    script = textwrap.dedent(
        """
        import sys
        import types

        pyside = types.ModuleType("PySide6")
        pyside.QtGui = types.SimpleNamespace(
            QPalette=types.SimpleNamespace(
                ColorRole=types.SimpleNamespace(Window=object())
            )
        )
        pyside.QtWidgets = types.SimpleNamespace(
            QApplication=types.SimpleNamespace(instance=lambda: None)
        )
        sys.modules["PySide6"] = pyside

        from molecule_editor.gui import theme

        sentinel = object()
        theme.light_application_palette = lambda: sentinel

        class Color:
            def __init__(self, value):
                self.value = value
            def lightness(self):
                return self.value

        class Palette:
            def __init__(self, value):
                self.value = value
            def color(self, _role):
                return Color(self.value)

        class LightNativeApp:
            def __init__(self):
                self.calls = []
            def palette(self):
                return Palette(240)
            def setStyle(self, style):
                self.calls.append(("style", style))
            def setPalette(self, palette):
                self.calls.append(("palette", palette))

        light_app = LightNativeApp()
        theme.apply_light_application_palette(light_app)
        assert light_app.calls == []

        class DarkNativeApp(LightNativeApp):
            def palette(self):
                return Palette(40)

        dark_app = DarkNativeApp()
        theme.apply_light_application_palette(dark_app)
        assert dark_app.calls == [("palette", sentinel)]

        class MinimalCapableApp:
            def __init__(self):
                self.calls = []
            def setStyle(self, style):
                self.calls.append(("style", style))
            def setPalette(self, palette):
                self.calls.append(("palette", palette))

        minimal = MinimalCapableApp()
        theme.apply_light_application_palette(minimal)
        assert minimal.calls == [("palette", sentinel)]
        """
    )
    subprocess.run([sys.executable, "-c", script], cwd=ROOT, check=True)
