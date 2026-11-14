# Native acceleration

Molevia has an **optional** C++ extension, `molecule_editor._molevia_native`. The application must continue through supported Python/SciPy/NumPy fallbacks when the extension is unavailable or disabled.

## Build locally

```bash
python -m pip install -e . --no-deps
```

The extension is built from the repository `native/` sources through `setup.py`.

## Runtime status and diagnostics

The public loader/diagnostic API is `molecule_editor.native`.

Useful checks:

```bash
python tools/check_native_acceleration.py
python tools/check_native_acceleration.py --json
python tools/check_native_acceleration.py --benchmark
```

The GUI also exposes the active C++/Python backend status.

## Environment switches

```text
MOLEVIA_DISABLE_NATIVE=1
```

Forces supported accelerated call sites to the fallback path.

```text
MOLEVIA_REQUIRE_NATIVE=1
```

Treats failure to load the native extension as an error. This is intended for development/packaging validation, not as a normal user requirement.

## Current accelerated areas

The exact function list is reported by `native_info()` for the compiled extension. Current C++ source groups include:

- point-charge ESP kernels,
- GTO/MO and quadratic-density point/regular-grid evaluation,
- quick-cleaning energy/gradient work,
- molecule bond inference,
- bond geometry generation,
- crystal graph/component processing,
- crystal symmetry/contact numeric kernels.

Python wrappers record native/fallback call counters so a loaded extension is not mistaken for proof that a particular hot path actually used C++.

## GTO regular-grid architecture

The current GTO path performs several exact optimizations before introducing the conservative MO cutoff:

1. **Prepared basis data** — Cartesian primitive normalization and coefficient/angular weights are precomputed before point/voxel loops.
2. **Shell-radial reuse** — consecutive functions sharing center, primitive data and total angular momentum reuse `dx/dy/dz`, `r²`, exponentials and the radial contraction while preserving original basis-function ordering.
3. **Optional OpenMP voxel parallelism** — independent regular-grid voxels are distributed across CPU threads when OpenMP is available.
4. **Conservative MO distance cutoff** — MO shell/primitive contributions may be skipped outside analytically derived Gaussian-tail bounds with a global pointwise error budget.

The quadratic/density evaluator uses the prepared/shell/OpenMP improvements but does not reuse the MO-specific cutoff policy as a substitute for a density-matrix error bound.

### OpenMP build/runtime controls

- `MOLEVIA_DISABLE_OPENMP_BUILD=1`: force sequential native build.
- `MOLEVIA_GTO_THREADS=<N>`: override the GTO regular-grid thread count.

OpenMP is capability-probed at build time. Unsupported compilers/platforms retain a sequential native build instead of failing the package build.

`molecule_editor.native.gto.gto_parallel_info()` reports the compiled/runtime state.

### MO cutoff controls

- `MOLEVIA_DISABLE_GTO_CUTOFF=1`: disable the MO cutoff for exact comparison/debugging.
- `MOLEVIA_GTO_CUTOFF_EPS=<positive float>`: development/benchmark override of the cutoff error budget.

Diffuse basis functions automatically receive larger cutoff radii because the bound is derived from the basis parameters rather than a fixed distance.

## Threading rule

OpenMP runs inside a heavy numerical request, but Molevia avoids launching multiple simultaneous full-core MO jobs. The GUI MO controller allows one heavy MO computation at a time and coalesces/queues newer requests.

Do not call Python/Qt/VTK object APIs from an OpenMP parallel region. Convert inputs to native arrays before entering the kernel and return plain numeric results to Python.

## Fallback contract

When adding a kernel:

- check function availability rather than only extension availability, because an older compiled extension may be on `sys.path`;
- preserve the existing Python/SciPy/NumPy path where the feature has one;
- treat native failure as a diagnosable fallback unless the user explicitly requires native mode;
- keep numeric parity and ordering conventions more important than speed.

## Interpreting speedups

A compiled extension does not make every operation faster. Speedup depends on whether the native kernel is on the hot path, workload size, memory traffic, thread count and cache behavior. Use dedicated benchmark tools for hardware-sensitive ratios and call counters to confirm backend selection.

For the MO end-to-end pipeline see `docs/developer/performance/mo_isosurface.md`.
