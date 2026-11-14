# User settings UI

## Preferences

`編集 -> 環境設定...` opens Molevia's category-based Preferences dialog. Persistent user choices are stored in the canonical `preferences.json` using `MoleviaPreferences` schema v3. The scoped-settings persistent layer also reads this canonical schema; the old flat `AppSettings` file is retained only as a legacy migration/mirror boundary.

Preferences are separated from session state, structure-specific overrides, and UI history. In particular, recent folders, window geometry, dock sizes, and the last selected item are not part of the Preferences schema.

The Preferences dialog provides category navigation, page-level reset, global reset, Apply/OK/Cancel semantics, a settings search field, and JSON import/export. Imported settings are validated and migrated in memory first; persistent storage is changed only after Apply or OK. Preferences export intentionally excludes UI state, recent-file history, credentials, SSH key material, and structure/session state.

The current categories include General, File Loading, Visual/Interaction, Builder, Calculation Programs, Remote/HPC, MO/Volume, Crystal, Output, Keyboard Shortcuts, and Advanced. New persistent user preferences should be declared in `MoleviaPreferences` rather than added as unrelated flat fields.

General stores the long-lived choices **remember previous workspace** and **remember window layout**. The corresponding concrete values (workspace mode, active tab, window geometry/state, and splitter sizes) are stored in `ui_state.json`. Advanced exposes only VTK prewarm, the Volume memory-warning threshold, diagnostics, and a reset of saved window/workspace UI state. Internal LOD, worker-count, render-debounce and cache thresholds remain implementation details.

The scoped settings precedence remains:

1. persistent Preferences,
2. runtime/session values,
3. structure-specific override when enabled.

Changing a persistent preference must not silently delete or overwrite a structure override.
