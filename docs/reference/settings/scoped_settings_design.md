# Molevia scoped settings design

This document describes the current scoped-settings design used by Molevia.

## Storage layers

Molevia resolves user-visible settings through three layers.

1. **Persistent layer**
   - Storage: `preferences.json` through `MoleviaPreferences` schema v3 and `PersistentSettingsProfile`.
   - Owner UI: 編集 -> 環境設定...
   - Purpose: startup defaults and user-wide persistent choices. Registry entries map to canonical Preferences through `SettingDefinition.persistent_path`.
   - Compatibility: legacy `app_settings.json` is migration/mirror data only; current runtime resolution does not use it as the persistent source.

2. **Runtime layer**
   - Storage: `GlobalRuntimeSettings`.
   - Owner UI: menu actions and tool-view controls while `個別設定を有効` is off.
   - Purpose: session-wide effective values. Runtime is initialized from persistent values at startup and can diverge during the session.

3. **Structure layer**
   - Storage: `Molecule.metadata["structure_settings"]`, selected per section by `Molecule.metadata["settings_scope"]`.
   - Owner UI: tool-view controls while `個別設定を有効` is on, plus tree bulk operations.
   - Purpose: per-structure overrides that travel with the molecule/project metadata.

Settings reads must go through `SettingsResolver`. Settings writes must go through `SettingsWriter` or a helper that delegates to it. UI code should not create or mutate `structure_settings` directly.

## Section-level scope

Scope is intentionally section-level, not key-level. The registered sections are:

- `visual`
- `crystal`
- `crystal_overlay`
- `analysis`
- `camera`

When a section is runtime-scoped, structure metadata must not be created just because a value is read. When a section is structure-scoped, the resolver first checks `structure_settings`, then legacy metadata compatibility, then runtime, then persistent fallback.

## Tool-view checkbox contract

Each scoped tool-view section follows the same UI pattern.

```text
[ ] 個別設定を有効    現在: 全体設定に追従
[既定値に戻す]
```

or:

```text
[x] 個別設定を有効    現在: この構造だけ
[既定値に戻す]
```

The behavior is fixed as follows.

- OFF: tool-view edits write to runtime and do not create a structure override.
- ON: tool-view edits write to the active molecule structure profile.
- OFF -> ON: existing structure values are preserved; otherwise the current runtime effective values are copied.
- ON -> OFF: the section scope returns to runtime. Existing structure values are retained but ignored while runtime-scoped.
- Reset while OFF: runtime section values are reset from persistent values.
- Reset while ON: structure section values are reset from persistent values.

## Dirty categories and redraw policy

Each registry key declares invalidation categories. Writers mark dirty categories on the affected molecule when a structure value changes. Runtime changes only redraw active structures immediately; hidden structures should not eagerly regenerate crystal packing or overlay geometry.

The DisplayGeometry cache key is limited to geometry-changing crystal-display settings and source structure identity. Material, overlay, and analysis settings are deliberately excluded so that appearance and analysis-condition edits do not invalidate cached packing geometry.

## Compatibility and migration

Legacy metadata remains readable through the migration compatibility layer. Runtime-scope reads are read-only and must not create `structure_settings`. Explicit migration and structure override activation may copy legacy values into `structure_settings` and mark schema-version metadata.

The schema metadata keys are:

- `settings_scope_schema_version`
- `structure_settings_schema_version`
- `settings_migration`

## Diagnostics

Help -> 診断情報... combines Qt-free scoped-settings and DisplayGeometry diagnostic producers with the other support sections. This keeps diagnostics testable without restoring separate developer-facing Help-menu entries.
