# Molevia development guide

This document describes the **current** development conventions for Molevia. Release history is in `docs/releases/CHANGELOG.md`.

Historical Stage/Priority implementation notes in `docs/archive/` record earlier decisions. Use the current [architecture guide](architecture.md) and [test matrix](testing.md) when changing code.

## Runtime and development dependencies

- `requirements.txt` contains broad lower bounds for active development.
- `requirements-lock-win.txt` pins the Windows runtime set used for packaging checks.
- `requirements-dev.txt` and `requirements-dev-lock-win.txt` add pytest and developer tooling.
- The optional C++ extension is built through `setup.py`; Molevia must continue to work when the extension is unavailable unless `MOLEVIA_REQUIRE_NATIVE=1` is explicitly set.

For a local native build:

```bash
python -m pip install -e . --no-deps
```

## Source layout and responsibility

Use the narrowest layer that owns the behavior:

- `molecule_editor/core/`: GUI-neutral molecule, parser, calculation, volumetric, cache, tracing, and workflow models.
- `molecule_editor/crystal/`: CIF/crystal models, packing, disorder/ADP, contacts, motifs, void/XRD, and crystal-specific analysis.
- `molecule_editor/rendering/`: VTK actor/mapper construction, rendering policies, geometry updates, LOD, orbital and volume rendering.
- `molecule_editor/gui/`: PySide6 dialogs, controllers, MainWindow mixins, user interaction, and main-thread rendering commits.
- `molecule_editor/native/` plus repository `native/`: optional C++ wrappers and kernels.
- `tools/`: profiling, diagnostics, packaging, release, and documentation utilities.

Do not move Qt or VTK imports into `core/` to solve an ownership problem. Move the GUI/rendering behavior into the corresponding layer instead.

## MainWindow and GUI extension rules

`gui/main_window.py` is application assembly and top-level wiring. New behavior should normally be added through an existing focused mixin/controller or a new small module under `gui/`.

Current examples include:

- file loading: `main_window_file_actions.py`
- tree selection: `main_window_tree_selection.py`
- view/state synchronization: `main_window_view_state.py`
- crystal actions/settings: `main_window_crystal_actions.py` and related crystal mixins
- calculation browser: `main_window_calculation_browser.py`
- molecular-orbital orchestration: `main_window_mo_analysis.py`

Use `gui/action_registry.py` for actions and `gui/icon_registry.py` for icons where practical. Keep line-count guardrails rather than raising them to accommodate new responsibilities.

## File and document I/O

New readers should enter through `core/document_io.py::read_structure_documents()` and return document wrappers where possible. `core/molecule_io.py::read_structure_file()` remains a compatibility API.

Use explicit load options and structured diagnostics instead of adding ad-hoc GUI-only parser flags. Long-running file reads should use the existing file-loader/worker infrastructure; Qt widget mutation remains on the GUI thread.

Standard file-open, file-save, and file-export dialogs must use `gui/file_dialogs.py` rather than calling `QFileDialog.getOpenFileName`, `getOpenFileNames`, or `getSaveFileName` directly. Open and Save share one persistent `last_file_dialog_directory` stored as UI history; an explicit valid workflow path may take initial-location precedence, and directory pickers remain separate because work/download folders are a different workflow state.

## Preferences and settings boundaries

Persistent user choices must be declared in `MoleviaPreferences`; new runtime code must not add unrelated fields to the legacy flat AppSettings compatibility model. Scoped settings map persistent registry keys to canonical Preferences with `persistent_path`, while session values and structure-specific overrides remain separate layers.

Concrete UI state such as recent folders, window geometry, dock/splitter state, active tabs, and workspace identity belongs to `config.ui_state`, not portable Preferences. A Preferences reset/import/export must not silently alter that UI state, and changing a persistent default must not delete a structure-specific override.

Preferences GUI modules must stay lightweight and must not import VTK or heavy numerical packages merely to construct the dialog. File selectors in Preferences must use the shared file-dialog helper (`gui/file_dialogs.py`) rather than direct `QFileDialog.getOpenFileName`/`getSaveFileName` calls.

## Editing and undo

- Treat one committed user operation as one undo record.
- Preview operations must not create undo records.
- Gate geometry edits with document capabilities; crystal/result/overlay documents are not interchangeable with an editable molecule.
- Prefer GUI-neutral edit/fragment/valence logic in `core/` and thin GUI controllers in `gui/`.

## Calculation programs

`core/program_registry.py` is the policy source for calculation-program support. Current first-class targets are Gaussian, xTB, PSI4, and LAMMPS. Molden remains an interchange format and ORCA/Q-Chem/CP2K readers are maintenance/foundation paths rather than the primary roadmap.

Program-neutral setup/result code should use the shared models under `core/calculation_*` and program-specific writers/readers. Remote execution logic belongs under `core/remote_*` and scheduler helpers rather than directly inside dialogs.

## FCHK, volume, and orbital code

Numerical basis/orbital code is GUI-neutral:

- `core/gto_basis.py`
- `core/gto_eval.py`
- `core/orbital_grid.py`
- `core/fchk.py`
- `core/fchk_visualization.py`
- `core/volumetric.py`

VTK conversion and surface extraction belong under `rendering/`. Interactive MO request/cache/worker logic belongs under `gui/main_window_mo_analysis.py` and the MO worker/scheduler modules.

The native extension is optional. Any new native path needs a supported Python fallback or an explicit documented reason that fallback is impossible.

## Crystal code

Keep crystal-specific parsing, packing, symmetry, contact analysis, disorder/ADP, void/XRD and motif logic in `molecule_editor/crystal/`. Generic molecule editing and generic rendering modules should not accumulate crystal business logic.

## Lazy import and startup policy

Molevia intentionally defers expensive optional imports and GUI construction. Import a heavy dialog, VTK component, SciPy feature, or analysis package at the point of first use unless it is required for initial window assembly.

Do not use function-local imports merely to hide a circular dependency. Lazy imports must correspond to a real startup/optional-feature boundary.

See `docs/developer/performance/startup.md` for the current startup policy.

## GUI-thread rule

Worker threads may perform parser, NumPy, and native numerical work when their inputs are immutable/snapshotted. VTK renderer/actor changes and Qt widget changes must be committed on the GUI thread.

For molecular orbitals, this is enforced by the current single-heavy-worker request controller: scalar-grid calculation runs off-thread and the actor/render commit runs on the GUI thread.

## Logging and diagnostics

Application logging uses the `molecule_editor` logger. Unexpected exceptions should retain full traceback information in logs while dialogs remain concise.

Use the existing diagnostics/status helpers instead of printing directly from GUI code.

## Documentation policy

`docs/` is the only hand-edited documentation source. Current documentation is divided into:

- `docs/user/`: user workflows and runtime Help source.
- `docs/reference/`: current behavior/reference material.
- `docs/developer/`: current architecture/development material.
- `docs/releases/`: changelog and version history.

`molecule_editor/docs/` is generated runtime Help content and must not become a second source of truth.

## Development checks and release workflow

Targeted checks should be selected from `docs/developer/testing.md`. The release tooling also exposes syntax/static/release-tree checks. A source release is built through:

```bash
python tools/build_release.py --out dist/Molevia_source.zip
```

Documentation packaging is manifest-driven; do not add a second manually maintained copy of Help Markdown.

## Further reading

- Architecture: `docs/developer/architecture.md`
- Test routing: `docs/developer/testing.md`
- Product specification: `docs/reference/specification.md`
- Feature matrix: `docs/reference/feature_matrix.md`
- Performance: `docs/developer/performance/overview.md`
- Release history: `docs/releases/CHANGELOG.md`
