# Molevia UX targets

This document defines the current product-level UX targets. The reference applications describe the expected workflow class; they are not claims of complete feature parity.

## Target classes

| Target area | Reference UX | Molevia interpretation |
|---|---|---|
| Molecular editor | GaussView-like | Build, edit, clean and prepare molecular structures and calculation inputs with predictable selection and undo/redo behavior. |
| Molecular/calculation viewer | ChemCraft-like | Inspect calculation results through structures, trajectories, spectra, orbitals, densities/cube surfaces, tables and export tools. |
| Molecular crystal viewer | Mercury-like | Inspect CIF data, packing, contacts, symmetry, disorder/ADP, analysis overlays and crystal-specific outputs. |

## Cross-cutting UX principles

1. Document capability must determine whether an operation is editable/read-only/analysis-only.
2. A committed editing gesture should map to a predictable undo unit; previews must not create undo history.
3. Expensive parsing/numerical work should use staged or worker execution where the current workflow supports it, while Qt/VTK renderer mutation remains on the GUI thread.
4. Repeated work should be avoided through cache/index reuse when correctness-preserving identity can be defined.
5. New GUI behavior should use focused controllers/mixins rather than growing `gui/main_window.py` without a clear ownership reason.
6. Core numerical/parser modules should remain independent of Qt/VTK unless the responsibility is explicitly rendering-related.
7. Scientific fallbacks/previews must remain distinguishable from exact data paths when both exist.

## Current status summary

| Area | Status | Current state |
|---|---|---|
| Molecule loading/editing | Implemented foundation | Major molecular formats, selection/editing, internal-coordinate changes, builder, H handling, quick cleaning and undo/redo are present. |
| Calculation setup | Implemented foundation | Gaussian/xTB plus PSI4/LAMMPS program infrastructure exists through shared setup/writer/result models; workflow depth varies by program. |
| Gaussian result viewing | Implemented foundation | Multi-job/structure browsing, trajectories, frequencies/spectra, scans/IRC, charges, NMR/dipole and classification metadata are supported. |
| FCHK MO rendering | Implemented | Exact GTO scalar-grid evaluation is used when required basis/coefficient fields are available; optimized native and Python fallback paths exist. |
| Electron/spin density rendering | Implemented foundation | Exact quadratic-density grid evaluation is available when required FCHK density data exist; fallback preview behavior remains for unsupported inputs. |
| Cube/surface viewing | Implemented foundation | Cube scalar volumes and multi-dataset cube reading are supported with VTK isosurface rendering. |
| Crystal visualization | Implemented foundation | CIF loading, packing, contacts, disorder/ADP, symmetry and multiple analysis workflows are present; Mercury-level workflow completeness is still a product target. |
| Performance/UX instrumentation | Implemented | Startup, general performance and semantic responsiveness tracing are opt-in; MO display has dedicated cache/worker/native/isosurface optimizations. |

## Molecular-orbital interaction target

For an FCHK orbital workflow, the intended interaction is:

1. Open/select the FCHK result.
2. Choose HOMO/LUMO or another drawable orbital.
3. Request the surface without replacing the molecular scene.
4. Keep the GUI responsive while an uncached scalar grid is generated.
5. Reuse an already generated orbital grid when the same orbital/grid identity is requested again.
6. Changing isovalue/color/opacity should not require recomputing the expensive GTO grid.
7. A newer orbital request must not be overwritten by a stale worker result.

The current implementation uses a bounded MO scalar-grid cache, a single-heavy-worker request controller, optional native GTO acceleration, Flying Edges and optional mesh smoothing. See `docs/developer/performance/mo_isosurface.md`.

## Density/cube target

Electron density, spin density and Cube workflows share the goal of fast, faithful scalar-field inspection. The density path currently shares lower-level native GTO/quadratic and Flying Edges improvements but does not automatically share every MO-specific cache/async/prefetch behavior.

## Calculation workflow target

Calculation setup/result functionality should converge on program-neutral shared models where possible. Gaussian, xTB, PSI4 and LAMMPS are the first-class program targets in `core/program_registry.py`; interchange/maintenance readers should not drive the primary UI architecture.

## Crystal workflow target

Crystal documents should remain distinct from normal editable molecular documents. Packing/contact/symmetry/disorder/analysis workflows should preserve crystallographic context while allowing explicit extraction when the user wants an ordinary molecule.

## Known gaps

Current limitations and incomplete parity areas are documented in `docs/user/known_limitations.md`. Current implementation status is summarized in `docs/reference/feature_matrix.md`.
