# Molevia

**Molevia** is a PySide6 + VTK desktop workbench for molecular editing, quantum-chemistry result viewing, and molecular-crystal inspection.

Current release: **Molevia beta 2.1.10**

Molevia targets a GaussView-class molecular builder/input workflow, a Chemcraft-class calculation-result viewer, and a Mercury-class crystal-structure viewer while keeping optional native acceleration and Python fallbacks.

## Main workflows

- Molecular editing, structure builder, undo/redo, geometry operations, and visualization.
- Gaussian/xTB input generation, input-file saving, local execution, remote Gaussian workflows, PSI4, and selected LAMMPS workflows.
- Gaussian/FCHK/cube/Molden and other supported calculation-result viewing, including spectra, trajectories, molecular orbitals, density/spin density, ESP, and volumetric surfaces.
- CIF/crystal packing, contacts, motifs, symmetry, overlays, diagnostics, and related crystallographic analysis.
- Optional C++ acceleration for GTO grids, ESP, crystal kernels, quick cleaning, and other numeric hot paths.

The checked-in `sample_project/` contains a small set of generic examples. Large calculation corpora and exploratory test artifacts are kept out of public source uploads.

## Install and run

Molevia requires Python **3.11 or newer**. Runtime dependencies are defined in `requirements.txt` and package metadata in `pyproject.toml`.

```bash
python -m pip install -e .
molevia
```

Or run directly from the repository root:

```bash
python main.py
python main.py sample.xyz
```

The compatibility launcher remains available as `molecular_editor.py`.

For reproducible Windows environments, use `requirements-lock-win.txt`. Development dependencies are in `requirements-dev.txt` and `requirements-dev-lock-win.txt`.

## Optional native acceleration

A compatible C++17 compiler can build `molecule_editor._molevia_native` during installation. Native acceleration remains optional; Python fallbacks are retained.

```bash
python tools/check_native_acceleration.py --require --benchmark
```

For comparison/debugging:

```bash
MOLEVIA_DISABLE_NATIVE=1 python main.py
```

See [`docs/developer/performance/native_acceleration.md`](docs/developer/performance/native_acceleration.md).

## Documentation

Start at [`docs/index.md`](docs/index.md). The documentation tree has one hand-edited canonical source under `docs/`:

- [`docs/user/`](docs/user/) — user manual, Help topics, troubleshooting, tutorials.
- [`docs/reference/`](docs/reference/) — product specification, feature matrix, settings and asset references.
- [`docs/developer/`](docs/developer/) — architecture, development, validation routing, performance, and release procedures.
- [`docs/releases/`](docs/releases/) — changelog and per-version release notes.

`molecule_editor/docs/` is generated from `docs/docs_manifest.toml` and contains only the runtime Help subset. Do not hand-edit it as a second documentation source.

## Development

Before making changes, check the [product specification](docs/reference/specification.md) and [architecture guide](docs/developer/architecture.md). The [test matrix](docs/developer/testing.md) lists checks by feature.

Install the development dependencies, including pytest-qt for GUI tests, with `python -m pip install -e ".[dev]"`. Run the following checks from the repository root.

```bash
python -m compileall -q molecule_editor tests tools
python tools/smoke_check.py
python tools/static_name_check.py molecule_editor
python tools/gui_refactor_check.py molecule_editor
python -m pytest -q
python tools/build_release.py --check-only
```

For the documentation layout itself:

```bash
python tools/sync_packaged_docs.py
python tools/check_docs.py
```

### Development disclosure

**OpenAI ChatGPT was used during the implementation of Molevia**, including code generation, refactoring, debugging, test generation, implementation planning, and documentation. The resulting code remains subject to human review and independent scientific validation. Use of ChatGPT does **not** imply that OpenAI has reviewed, validated, endorsed, or supports Molevia or its scientific results.

## Packaging and release

Release documentation is centralized under [`docs/developer/release/`](docs/developer/release/). The required documentation set is declared once in `docs/docs_manifest.toml` and consumed by packaging/release tools.

Source release:

```bash
python tools/build_release.py
```

PyPI artifacts:

```bash
python tools/build_pypi_package.py --out-dir dist/pypi
```

Repository-oriented GitHub source ZIP (excludes local agent files, historical beta evidence, and bulk sample corpora):

```bash
python tools/make_github_upload_zip.py dist/Molevia_github_upload.zip
```

Minimal GitHub runtime/source ZIP:

```bash
python tools/make_github_release_zip.py dist/Molevia_runtime.zip
```

See [`docs/developer/release/release_checklist.md`](docs/developer/release/release_checklist.md), [`docs/developer/release/distribution.md`](docs/developer/release/distribution.md), and [`docs/releases/CHANGELOG.md`](docs/releases/CHANGELOG.md).

## Repository hygiene

Public source uploads include the application, contributor documentation, tests, and a small curated sample set. Local agent instructions, historical beta evidence, profiling output, caches, and bulk calculation datasets are excluded. The `sample_project/manifest.json` file lists the samples included in the public tree.

## Wheel build

Molevia can be built as a PEP 517 wheel. On Windows, the wheel build also compiles the dedicated native `Molevia.exe` launcher and installs it into the target Python environment's `Scripts` directory.

```powershell
python -m pip install build
python tools/build_wheel.py --clean
python tools/verify_wheel.py
```

The Windows launcher is not generated from `[project.gui-scripts]`; it is a small C++ launcher that locates a nearby `pythonw.exe` and starts `pythonw.exe -m molecule_editor`.

## License

Molevia is distributed under the [MIT License](LICENSE). Third-party components retain their own license terms; see [`docs/user/license_and_third_party.md`](docs/user/license_and_third_party.md).
