from __future__ import annotations


class MainWindowDiagnosticsMixin:
    def show_settings_diagnostics(self) -> None:
        from molecule_editor.settings.diagnostics import settings_diagnostics_text

        text = settings_diagnostics_text(
            preferences=self.preferences,
            runtime_settings=self.runtime_settings,
            resolver=self.settings_resolver,
            molecule=getattr(self.view, "molecule", None),
            registry=self.settings_registry,
        )
        self._show_text_dialog("設定診断", text)

    def show_display_geometry_cache_status(self) -> None:
        from molecule_editor.settings.diagnostics import display_geometry_cache_diagnostics_text

        text = display_geometry_cache_diagnostics_text(getattr(self, "display_geometry_cache", None))
        self._show_text_dialog("DisplayGeometry cache 状態", text)

    @staticmethod
    def _safe_support_text(producer, fallback_title: str) -> str:  # noqa: ANN001
        try:
            return str(producer())
        except Exception as exc:  # pragma: no cover - defensive support path
            return f"{fallback_title}: unavailable ({type(exc).__name__}: {exc})"

    def show_support_diagnostics(self) -> None:
        from molecule_editor.config.logging_config import default_log_dir
        from molecule_editor.core.support_diagnostics import support_log_information_text
        from molecule_editor.core.system_information import system_information_text
        from molecule_editor.gui.support_diagnostics_dialog import SupportDiagnosticsDialog
        from molecule_editor.gui.gui_diagnostics import (
            qt_runtime_diagnostics_text,
            vtk_render_diagnostics_text,
            window_state_diagnostics_text,
        )
        from molecule_editor.native import diagnostics_text
        from molecule_editor.settings.diagnostics import display_geometry_cache_diagnostics_text, settings_diagnostics_text

        system_text = self._safe_support_text(system_information_text, "System information")
        self._refresh_native_status_widget()
        acceleration_text = self._safe_support_text(lambda: diagnostics_text(refresh=False), "Native acceleration")
        settings_text = self._safe_support_text(
            lambda: settings_diagnostics_text(
                preferences=self.preferences,
                runtime_settings=self.runtime_settings,
                resolver=self.settings_resolver,
                molecule=getattr(self.view, "molecule", None),
                registry=self.settings_registry,
            ),
            "Settings diagnostics",
        )
        display_cache_text = self._safe_support_text(
            lambda: display_geometry_cache_diagnostics_text(getattr(self, "display_geometry_cache", None)),
            "DisplayGeometry cache",
        )
        gui_runtime_text = self._safe_support_text(
            lambda: qt_runtime_diagnostics_text(self),
            "GUI runtime diagnostics",
        )
        window_state_text = self._safe_support_text(
            lambda: window_state_diagnostics_text(self),
            "Window state diagnostics",
        )
        vtk_render_text = self._safe_support_text(
            lambda: vtk_render_diagnostics_text(getattr(self, "view", None)),
            "VTK render diagnostics",
        )
        log_text = self._safe_support_text(support_log_information_text, "Log information")
        dialog = SupportDiagnosticsDialog(
            self,
            system_text=system_text,
            acceleration_text=acceleration_text,
            settings_text=settings_text,
            display_cache_text=display_cache_text,
            gui_runtime_text=gui_runtime_text,
            window_state_text=window_state_text,
            vtk_render_text=vtk_render_text,
            log_text=log_text,
            log_directory=default_log_dir(),
        )
        dialog.exec()
