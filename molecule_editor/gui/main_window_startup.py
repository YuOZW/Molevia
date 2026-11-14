from __future__ import annotations

"""MainWindow startup-state initialization helpers.

The goal is to keep construction-time state setup out of ``main_window.py``
without changing startup behavior.  Later lazy-import work can build on these
small entry points.
"""

from PySide6 import QtCore, QtWidgets

from molecule_editor.version import APP_DISPLAY_NAME


class MainWindowStartupMixin:
    """Initialization helpers used by ``MainWindow.__init__``."""

    def _initialize_window_chrome(self) -> None:
        from molecule_editor.config.preferences_store import app_settings_from_preferences, load_startup_preferences
        from molecule_editor.gui.app_icon import apply_app_icon
        from molecule_editor.settings import (
            DEFAULT_SETTINGS_REGISTRY,
            DisplayGeometryCache,
            GlobalRuntimeSettings,
            SettingsResolver,
            SettingsWriter,
            PersistentSettingsProfile,
        )

        self._initialize_status_bar()
        self.preferences = load_startup_preferences()
        # ``app_settings`` remains a derived compatibility view for legacy plugins
        # and old test hooks only. Runtime/scoped settings use Preferences directly.
        self.app_settings = app_settings_from_preferences(self.preferences)
        self.settings_registry = DEFAULT_SETTINGS_REGISTRY
        self.persistent_settings_profile = PersistentSettingsProfile(self.preferences, self.settings_registry)
        self.runtime_settings = GlobalRuntimeSettings.from_preferences(self.preferences, self.settings_registry)
        self.settings_resolver = SettingsResolver(
            self.preferences, self.runtime_settings, self.settings_registry,
            persistent_profile=self.persistent_settings_profile,
        )
        self.settings_writer = SettingsWriter(
            self.preferences, self.runtime_settings, self.settings_registry,
            persistent_profile=self.persistent_settings_profile,
        )
        self.display_geometry_cache = DisplayGeometryCache()
        apply_app_icon(self)
        self.setWindowTitle(APP_DISPLAY_NAME)
        self.resize(1420, 920)
        self.setAcceptDrops(True)

    def _initialize_document_startup_state(self) -> None:
        self.molecules = []
        self._mol_tree_items = {}
        self._file_tree_items = {}
        self._structure_sets = {}
        self._current_tree_summary = None
        self._current_view_center_key = None
        self._file_group_counter = 0
        self._view_center_key_index = {}
        self._view_center_key_index_dirty = False
        self._is_closing = False

    def _initialize_file_loading_state(self) -> None:
        from molecule_editor.gui.file_loader import StructureFileLoader

        self._file_loading_active = False
        self._file_loader_loaded_any = False
        self._file_loading_progress_bar = None
        self._file_loading_cancel_button = None
        self._file_loading_cancel_requested = False
        self._file_loading_total = 0
        self._file_loading_completed = 0
        self._file_loader = StructureFileLoader(
            self,
            auto_bond_order_inference=self.preferences.visual.auto_bond_order_inference,
            load_preferences=getattr(getattr(self, "preferences", None), "file_loading", None),
            crystal_display_preferences=getattr(getattr(self, "preferences", None), "crystal_display", None),
        )
        self._file_loader.startedWithTotal.connect(self._on_file_loading_started)
        self._file_loader.resultReady.connect(self._on_file_loaded_async)
        self._file_loader.progressChanged.connect(self._on_file_loading_progress)
        self._file_loader.parserProgressChanged.connect(self._on_file_loading_parser_progress)
        self._file_loader.finished.connect(self._on_file_loading_finished)

    def _initialize_input_event_startup_state(self) -> None:
        self._drop_event_widgets: set[QtCore.QObject] = set()
        self._global_event_filter_installed = False

    def _connect_application_shutdown(self) -> None:
        app = QtWidgets.QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._shutdown_vtk_resources)
