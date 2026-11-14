from __future__ import annotations

from molecule_editor.gui.preferences.dialog import PreferencesDialog


class PreferencesController:
    def __init__(self, main_window) -> None:
        self.main_window = main_window

    def show(self, preferences, *, apply_callback):
        dialog = PreferencesDialog(preferences, self.main_window, apply_callback=apply_callback)
        return dialog.exec()
