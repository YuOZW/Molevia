# Molecular-orbital and isosurface performance architecture

This document describes the current interactive MO pipeline. Version history is recorded in `docs/releases/`.

## Current interactive MO pipeline

```text
FCHK / molecule metadata
  ↓
lazy orbital/basis fields
  ↓
MO grid cache lookup
  ├─ hit ───────────────────────────────┐
  └─ miss                              │
       ↓                               │
single-heavy-worker request controller │
       ↓                               │
GTO scalar grid                        │
  ├─ Python/NumPy fallback             │
  └─ optional native kernel            │
       ├ prepared normalization/weights │
       ├ shell-radial reuse             │
       ├ optional OpenMP voxel loop     │
       └ conservative MO cutoff         │
       ↓                               │
cache scalar CubeData  ◀────────────────┘
       ↓
main-thread VTK conversion / actor commit
       ↓
vtkFlyingEdges3D (+isovalue)
       ↓
optional windowed-sinc mesh smoothing
       ↓
mapper / positive and negative actors
       ↓
render
```

## Cache-first scalar grids

`core/mo_grid_cache.py` stores generated scalar `CubeData`, not VTK actors. The cache key includes document/source identity, geometry, orbital index, spin, coefficient/basis revision and scalar-grid policy.

Display-only changes such as isovalue, color, opacity, camera and the default mesh-smoothing policy do not require a new GTO grid. The cache is bounded (LRU) rather than unbounded.

## Async request lifecycle

Interactive MO grid calculation uses a dedicated controller (`gui/mo_compute_worker.py`) orchestrated from `gui/main_window_mo_analysis.py`.

- Heavy MO work runs outside the GUI thread.
- VTK renderer/actor changes remain on the GUI thread.
- Requests carry an identity and current molecule/cache identity.
- A stale worker result cannot overwrite a newer MO selection.
- Pending requests are coalesced; the controller does not intentionally run multiple heavy MO jobs in parallel.
- A cache hit bypasses the worker.

## Native GTO hot path

See `docs/developer/performance/native_acceleration.md` for details. The interactive MO path can use prepared GTO data, shell-radial reuse, OpenMP voxel parallelism and the conservative MO distance cutoff while retaining a Python fallback.

## Isosurface extraction

`rendering/orbital_isosurface.py` uses `vtkFlyingEdges3D` for positive and negative MO surfaces.

The default interactive policy extracts the mesh directly from the GTO grid. If smoothing is enabled, Flying Edges omits normals, a light `vtkWindowedSincPolyDataFilter` adjusts the smaller polygon mesh, and `vtkPolyDataNormals` recomputes point normals afterward.

This avoids making a larger interpolated 3-D scalar volume solely to produce a visually smoother MO surface.

MO grids keep their origin and final grid point exactly at the molecule bounds plus the requested padding. Point counts use `ceil` for adequate sampling, then each axis's effective step is adjusted to fit those fixed endpoints. Without this adjustment, a Low-quality grid could extend by almost one coarse voxel beyond a High-quality grid and make its lobes appear physically larger.

## Surface pipeline selection

`core/mo_surface_policy.py` supports internal A/B policies through:

```text
MOLEVIA_MO_SURFACE_PIPELINE=mesh_smooth   # default
MOLEVIA_MO_SURFACE_PIPELINE=legacy
MOLEVIA_MO_SURFACE_PIPELINE=direct
```

- `mesh_smooth`: direct Flying Edges plus optional mesh smoothing.
- `legacy`: retained interpolated-volume behavior for comparison/diagnostics.
- `direct`: direct Flying Edges without smoothing.

The legacy option is a diagnostic/compatibility path, not a reason to invalidate the default cache unnecessarily.

## Idle nearby-orbital precompute

`gui/mo_idle_precompute.py` can fill the existing bounded cache with nearby HOMO/LUMO-region grids after an idle delay.

Foreground requests take priority. Prefetch work is cache-only and must not update the renderer. Document/geometry changes invalidate stale prefetch results through the same request/cache identity rules.

## Single render commit

The requested isovalue is passed when the cube is attached so the foreground MO path does not first render a suggested isovalue and immediately rebuild/render the requested one.

## Density and spin-density relationship

Electron/spin density shares important lower-level improvements:

- prepared native GTO data,
- optional OpenMP regular-grid evaluation,
- shell-radial reuse,
- Flying Edges surface extraction.

When a source has occupied MO coefficients but no packed density matrix, the density evaluator uses a fused occupied-orbital grid kernel: basis values are evaluated once per voxel and all occupied orbitals are accumulated in that pass. This replaces the older fallback that regenerated the same GTO grid once for every occupied orbital. The optional native kernel parallelizes only the outer voxel loop; NumPy provides the compatible fallback.

For electron/spin density, High is also used as a reference for grid safety. If its requested 0.25 Å spacing must be coarsened by the shared per-axis or voxel cap, High, Medium, and Low all use that same cap-constrained spacing. This prevents a large molecule from changing density-isosurface topology merely because one quality setting crosses a grid cap; below the cap, the usual quality-specific spacing remains available.

The current density path in `main_window_mo_analysis.py` still calls `make_molecule_density_preview_cube()` synchronously. The fused evaluator substantially reduces its numerical work, but the MO-specific scalar-grid LRU, stale-request worker controller, idle prefetch and default mesh-smoothing policy are not automatically the density workflow.

## Performance tracing

The MO path emits spans/events for major stages including request, cache lookup/hit, basis/grid generation, native/Python work, VTK conversion, interpolation where applicable, positive/negative isosurface extraction, actor commit, render and total latency.

Use the general tracing workflow from `docs/developer/performance/tracing.md` and the dedicated benchmark tool:

```bash
python tools/benchmark_mo_pipeline.py
```

The benchmark separates scalar-grid work from VTK/isosurface work so a faster mesh algorithm is not mistaken for a faster GTO evaluator, and vice versa.

## Correctness priorities

Performance changes must preserve:

- MO coefficient/basis ordering,
- positive/negative phase meaning and colors,
- alpha/beta channel identity,
- requested isovalue,
- scalar-grid origin/spacing/dimensions,
- nodal topology and chemically meaningful small lobes.

Cache or stale-result errors are correctness failures even if they make a workflow appear faster.
