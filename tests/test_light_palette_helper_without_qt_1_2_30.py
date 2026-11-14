from __future__ import annotations

import subprocess
import sys
import textwrap


def test_light_palette_helper_accepts_minimal_app_without_qapplication_api() -> None:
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

        class MinimalApp:
            pass

        theme.apply_light_application_palette(MinimalApp())

        calls = []

        class CapableApp:
            def setStyle(self, style):
                calls.append(("style", style))

            def setPalette(self, palette):
                calls.append(("palette", palette))

        theme.apply_light_application_palette(CapableApp())
        assert calls == [("palette", sentinel)]
        """
    )
    subprocess.run([sys.executable, "-c", script], check=True)
