# Molevia architecture

This document is the canonical architecture reference for Molevia. It describes the current module boundaries and invariants that implementation work must preserve. Historical roadmap stages and refactoring notes are outside the current contributor documentation.

## 1. Architectural goals

Molevia is a PySide6 + VTK desktop workbench with GUI-heavy workflows and optional native numerical acceleration. The architecture should keep these properties:

- chemistry, parsing, calculation, and document logic remain usable without importing GUI code;
- VTK construction stays outside the GUI-neutral data model;
- expensive optional dependencies and dialogs remain lazy where startup does not require them;
- long numerical work can leave the GUI thread while Qt/VTK UI commits remain on it;
- native acceleration is optional and must retain a Python fallback unless a feature explicitly documents otherwise;
- large compatibility modules are split by responsibility instead of raising architecture guardrails as the first response.

## 2. Source tree responsibilities

| Path | Responsibility | Boundary rule |
|---|---|---|
| `main.py` | Primary application entry point. | Keep thin; delegate startup orchestration. |
| `molecular_editor.py` | Compatibility entry point. | Delegate to the same startup path as `main.py`. |
| `molecule_editor/app.py`, `app_startup.py` | QApplication construction and startup dispatch. | Do not move parser or chemistry logic here. |
| `molecule_editor/core/` | GUI-neutral chemistry, models, parsers, calculations, volumetric data, workflow state. | Must not depend on `gui`; avoid Qt/VTK imports at module import time. |
| `molecule_editor/io/` | Reader registration and lazy file dispatch. | Register lazy reader/module paths instead of eagerly importing every parser. |
| `molecule_editor/crystal/` | CIF, symmetry, packing, contacts, crystal analysis. | Keep search/expansion bounded and independent of MainWindow. |
| `molecule_editor/rendering/` | VTK actor/mapper/pipeline helpers and display policy. | May depend on core data, but not on `gui/main_window.py`. |
| `molecule_editor/gui/` | PySide6 widgets, dialogs, MoleculeView, MainWindow assembly and feature controllers. | Put feature behavior in focused modules/mixins rather than growing `main_window.py`. |
| `molecule_editor/gui/calculation_setup/` | Calculation setup models/controllers/panels. | Keep program-specific behavior modular. |
| `molecule_editor/gui/jobs/` | Remote-job and job-dashboard GUI helpers. | Keep transports and scheduler logic mockable outside the GUI. |
| `molecule_editor/native/` | Optional C++ kernels and native build support. | No required dependency on the native extension from core behavior. |
| `molecule_editor/assets/` | Icons, builder fragments, and other application assets. | Register shared GUI assets through the existing registries. |
| `tests/` | Regression, architecture, parser, model, packaging, and GUI-smoke coverage. | Route coverage by `docs/developer/testing.md`. |
| `tools/` | Static checks, profiling, docs sync, packaging, and release utilities. | Avoid user secrets and machine-specific state in artifacts. |
| `docs/` | Canonical documentation source. | `molecule_editor/docs/` is generated runtime Help, not a second source of truth. |

## 3. Dependency direction

Preferred direction:

```text
gui -> rendering -> core
 gui -> crystal -> core
 gui -> io -> core
 tools/tests -> application modules
```

Forbidden or strongly discouraged direction:

```text
core -> gui
core -> PySide6
core -> VTK at import time
io -> gui
crystal -> gui/main_window
rendering -> gui/main_window
```

Callbacks, immutable snapshots, result objects, and signals should carry data upward instead of importing GUI modules downward.

## 4. MainWindow and GUI extension policy

`gui/main_window.py` is application assembly and top-level wiring. New feature behavior should follow this order:

1. use an existing controller/mixin when one already owns the workflow;
2. create a focused module under `molecule_editor/gui/` when no owner exists;
3. register actions through `gui/action_registry.py` where applicable;
4. register reusable icons through `gui/icon_registry.py`;
5. keep chemistry/file-format/numerical logic in `core/`, `crystal/`, or `rendering/`.

The line-count checks in `tests/test_architecture_guards.py` are architectural signals. Split responsibility before raising a threshold.

## 5. Document and editing invariants

- File opening should use the document I/O/reader-registry path rather than adding new parser dispatch inside MainWindow.
- Large or multi-file reads should use the existing loader/worker infrastructure when synchronous work would block the event loop.
- Editing operations must respect `DocumentCapabilities` and read-only document types.
- Geometry edits use the shared edit-history snapshot conventions so one committed user operation creates one undo record and clears redo.
- Preview operations must not create committed undo records.
- Selection state and active-document identity must not be confused with mutable chemistry state.

## 6. Lazy import and startup policy

Heavy dialogs, VTK components, plotting stacks, SciPy-dependent analysis, and optional program integrations should be imported at first use when they are not required for initial window assembly.

Do not use function-local imports merely to conceal a circular dependency. A lazy import should correspond to a genuine startup or optional-feature boundary.

The current startup policy and profiling tools are documented in `docs/developer/performance/startup.md`.

## 7. GUI-thread and worker policy

Worker threads may perform parser, NumPy, and native numerical work when inputs are immutable or snapshotted. Qt widget mutation and VTK renderer/actor commits remain on the GUI thread.

The molecular-orbital pipeline is the reference pattern: cache lookup and heavy scalar-grid evaluation are separated from main-thread actor/render commit, and stale request identities cannot overwrite newer user intent.

Avoid running multiple full-CPU numerical workers concurrently when an inner native kernel already uses OpenMP.

## 8. Native acceleration policy

`molecule_editor._molevia_native` is optional. Call sites should preserve:

```text
native available -> accelerated path
native unavailable/disabled -> Python path
```

Native/Python parity matters especially for GTO, ESP, geometry, bond inference, and crystal kernels. Runtime controls such as native-disable/require flags are part of the current behavior contract.

See `docs/developer/performance/native_acceleration.md` for the present native architecture.

## 9. High-risk invariants

### CIF and periodic structures

- distinguish fractional coordinates, cartesian coordinates, displayed wrapped images, and completion/search images;
- keep unit-cell display ranges separate from packing/completion search ranges;
- keep molecule completion and contact expansion bounded;
- do not replace component-aware logic with unbounded all-atom scans.

### Gaussian, FCHK, GTO, and volumetric grids

- Gaussian logs are order-sensitive; do not globally deduplicate lines unless parser behavior explicitly permits it;
- FCHK/GTO convention changes require preserving basis/MO coefficient ordering and numeric meaning;
- Cube compatibility depends on origin, axes, dimensions, scalar ordering, and data shape;
- positive/negative MO phase, spin channel, MO index, and isovalue semantics must remain stable.

### GUI and compatibility

- keep compatibility aliases/wrappers when existing call sites still rely on them unless the migration is intentional;
- offscreen GUI support should remain possible where PySide6/VTK are installed;
- runtime Help topic identifiers should remain stable when documentation paths are reorganized.

## 10. Documentation architecture

`docs/` is the only hand-edited documentation source:

- `docs/user/`: end-user workflows and runtime Help source;
- `docs/reference/`: current product/reference behavior;
- `docs/developer/`: current architecture, development, testing, and performance guidance;
- `docs/releases/`: changelog and release history;

`molecule_editor/docs/` is generated from `docs/docs_manifest.toml` and contains only packaged runtime Help.

Runtime Help follows a single-source design:

- user-facing prose is authored only in canonical `docs/user/*.md` plus explicitly packaged current release notes;
- `core.help_topics` owns stable topic metadata, search, and context routing without Qt dependencies;
- `gui.help_controller` lazily owns one non-modal Help Center per MainWindow;
- `gui.help_center` renders Markdown and handles navigation/search;
- GUI modules should open Help through the controller rather than hard-code Help prose or create independent Help viewers;
- About is a dedicated GUI dialog that reads the current version from `molecule_editor.version` and must not duplicate feature-matrix capability status;
- copyable system information is assembled by `core.system_information` through package metadata so About does not intentionally trigger heavy VTK/NumPy/SciPy imports.
- persistent Preferences store long-lived user choices only; concrete window geometry, dock/splitter state, active tabs, workspace identity, and recent-folder history belong to `config.ui_state`.
- scoped-settings persistent resolution reads `MoleviaPreferences` directly through registry `persistent_path` mappings; `AppSettings` is a legacy migration/mirror compatibility boundary and must not become a second runtime source of truth.
- Preferences GUI modules remain lazy/lightweight: do not import VTK or heavy numerical modules, and use the shared file-dialog helper for file selection.
- the boolean choice to remember workspace/window state belongs to `MoleviaPreferences.general`; the remembered values themselves must not be added to Preferences export/import.
- restoring a non-default main side tab is deferred until after first show so UI-state restoration does not defeat lazy startup construction.
- the top-level Help menu contains user-facing Help/product/support entry points only; internal settings, DisplayGeometry, or native diagnostic actions stay behind the consolidated **診断情報...** entry;
- `gui.support_diagnostics_dialog` owns the consolidated Diagnostic support UI while existing diagnostic producers remain reusable data/text sources; failure of one diagnostic producer must not prevent the remaining sections from opening;
- diagnostic dialogs that offer related Help route through the shared `HelpController` callback instead of creating an independent Help viewer;
- current runtime Help must not retain historical release notes, removed UI concepts, or obsolete capability statements; historical context belongs in release notes.

Keep architecture and test-routing guidance centralized in this document and `docs/developer/testing.md`.

## 11. Release and validation boundaries

Release/document inclusion is defined by the docs manifest and release tooling rather than duplicated lists in prose. `tools/build_release.py` also enforces architecture line targets for high-risk large modules.

Use these references for current work:

- Product behavior: `docs/reference/specification.md`
- Feature status: `docs/reference/feature_matrix.md`
- Development policy: `docs/developer/development.md`
- Test routing: `docs/developer/testing.md`
- Performance architecture: `docs/developer/performance/overview.md`
- Manual desktop scenarios: `docs/developer/manual_regression_scenarios.md`
- Release history: `docs/releases/CHANGELOG.md`
