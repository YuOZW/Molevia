# Molevia feature matrix

This matrix describes the **current codebase**. Version-by-version changes are in `docs/releases/CHANGELOG.md`.

Status terms:

- **Implemented**: current workflow exists in the codebase.
- **Partial**: usable foundation exists, but the target UX is not complete.
- **Interchange / maintenance**: supported for compatibility rather than as a primary product target.

## Molecular editor / builder

| Feature | Status | Current implementation / limits |
|---|---|---|
| Structure loading | Implemented | XYZ, Gaussian log/out/FCHK/input, Cube, PDB, MOL, MOL2, SDF, CIF and calculation-result formats are dispatched through the document/reader layer. |
| Structure saving/export | Partial | Core molecule and selected format exports exist; format-specific metadata round-trips vary by format. |
| Atom/bond editing | Implemented | Selection, deletion, bond-order edits, coordinate transforms and internal-coordinate editing are available for editable documents. |
| Structure Builder | Partial | Element/fragment attachment, leaving-H handling, functional groups, undo-safe commits and quick cleaning exist; GaussView-level breadth is not complete. |
| Geometry cleaning | Partial | Internal quick cleaning and RDKit-backed paths exist where available. |
| Undo/redo | Implemented | Shared edit history is used for committed geometry operations; read-only document capability checks remain required. |
| Appearance controls | Implemented | Atom/bond styles, labels, visual presets, camera/display settings and export-oriented rendering controls are present. |

## Calculation setup and execution

`molecule_editor.core.program_registry` is the current program policy source.

| Program | Support level | Input | Results | Run model |
|---|---|---:|---:|---|
| Gaussian | First-class | Yes | Yes | Remote execution is the standard target; local Gaussian is not the default policy. |
| GRRM17 | First-class input | Yes | No | GRRM17 AFIR input generation and validation only; run it in a licensed GRRM environment. |
| xTB | First-class | Yes | Yes | Local or remote. |
| PSI4 | First-class | Yes | Yes | Local or remote workflow foundation exists. |
| LAMMPS | First-class | Yes | Yes | Input/log/trajectory workflow; force-field assignment remains explicit/metadata-driven. |
| Gaussian Cube | Interchange | N/A | Yes | Scalar-volume interchange. |
| Molden | Interchange | N/A | Yes | Structure/orbital/frequency interchange reader. |
| ORCA | Maintenance | No | Reader retained | Not a current feature-expansion target. |
| Q-Chem / CP2K | Maintenance/foundation | No | Foundation readers | Not primary workflow targets. |

Shared calculation setup/result models live under `core/calculation_*`; remote profiles/transports/workflows live under `core/remote_*`.

## Calculation-result viewer

| Feature | Status | Current implementation / limits |
|---|---|---|
| Gaussian job browser | Implemented foundation | Multi-job tree, structures/trajectories, energies, frequencies, scans/IRC, charges, NMR, dipole and classification metadata are supported by the Gaussian parser/browser stack. |
| Gaussian route/job classification | Implemented | Route-first classification, route tokenization, wavefunction-stability classification and machine-readable provenance are present. |
| FCHK lazy loading | Implemented | Geometry-first read and deferred heavy fields reduce initial file-open cost. |
| FCHK MO display | Implemented | Exact GTO grid generation when required basis/coefficient data are present, with Python fallback and optimized native path. |
| Electron/spin density | Implemented foundation | Exact quadratic-density grid path exists when density matrices are available, with fallback preview behavior for unsupported cases. |
| Cube display | Implemented foundation | Signed/unsigned scalar volumes, isosurfaces and other display modes are supported; multi-dataset Gaussian cube files are parsed. |
| Trajectory viewer | Implemented foundation | Shared trajectory models/readers cover Gaussian/XYZ/LAMMPS-style time-series structures. |
| Result Dashboard | Implemented foundation | Normalized calculation-result presentation exists across supported reader paths. |

## Molecular-orbital and surface performance

| Area | Current state |
|---|---|
| Isosurface extraction | `vtkFlyingEdges3D` is the default orbital/volume extraction path. |
| MO scalar-grid cache | Bounded cache-first reuse keyed by document/source/geometry/orbital/spin/basis/grid identity. |
| MO worker | One heavy foreground/background MO calculation at a time; stale requests do not overwrite current display. |
| Native GTO | Prepared normalization/weights, optional OpenMP voxel parallelism, shell-radial reuse and conservative MO cutoff. |
| Interactive MO smoothing | Direct Flying Edges from the GTO grid plus optional windowed-sinc mesh smoothing; legacy volume interpolation remains available for A/B checks. |
| Idle MO precompute | Nearby orbitals may be prefetched into the bounded cache while the UI is idle. |
| Density sharing | Native quadratic-grid and Flying Edges improvements apply, but the MO-specific cache/async/prefetch policy is not the density workflow. |

See `docs/developer/performance/mo_isosurface.md`.

## Crystal / CIF viewer

| Feature | Status | Current implementation / limits |
|---|---|---|
| CIF loading | Implemented | Crystal documents, validation metadata and lazy/multi-block handling are present. |
| Packing display | Implemented foundation | Asymmetric unit, unit-cell and expanded/surrounding packing workflows are available. |
| Disorder / occupancy / ADP | Implemented foundation | Validation, disorder filtering, ADP helpers and ellipsoid-related models are present. |
| Symmetry / standardization | Implemented foundation | Symmetry helpers and optional standardization paths exist. |
| Contact analysis | Implemented foundation | Short contacts, hydrogen bonds, halogen bonds, pi-related interactions, filtering and interaction exploration are available. |
| Motif / packing analysis | Partial | Motif search, packing comparison/similarity and related analysis helpers exist. |
| Void / XRD | Partial | Void-grid and powder-XRD analysis foundations are implemented. |
| Publication/export helpers | Partial | Crystal publication/export helpers exist; Mercury-level workflow polish is not complete. |

## Architecture and quality infrastructure

| Area | Current state |
|---|---|
| MainWindow decomposition | Behavior is split across focused mixins/controllers rather than concentrated in `main_window.py`. |
| Architecture guardrails | Large-file line targets are enforced by architecture checks. |
| Action/icon registries | Shared registries exist for menu/action and icon ownership. |
| Optional native extension | C++ acceleration is optional; Python fallback remains the default compatibility contract. |
| Startup/performance tracing | Startup, general performance and UX responsiveness tracing are opt-in and disabled in normal runs. |
| Release tooling | Source/PyPI/GitHub package tools and release-manifest validation are present. |
| Documentation | `docs/` is canonical; runtime Help is generated as a small package subset. |

## Long-term UX targets

Molevia continues to target:

- GaussView-like molecular building and calculation setup,
- ChemCraft-like calculation-result viewing,
- Mercury-like crystal viewing and analysis.

These are product targets, not claims of complete parity. Current limitations are documented in `docs/user/known_limitations.md`.
