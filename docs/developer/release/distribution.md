# Distribution

This document summarizes local distribution workflows for Molevia beta.

## Current release label

The application displays:

```text
Molevia beta 2.1.10
```

The Python package version is PEP 440 compliant:

```text
2.1.10
```

## Source install

```bash
python -m pip install -e .
molevia
```

A normal install also builds the optional C++ extension when a compatible compiler is available:

```bash
python -m pip install .
```

## Source release ZIP

Build a source release ZIP and manifest:

```bash
python tools/build_release.py
```

Validate the tree without writing a ZIP:

```bash
python tools/build_release.py --check-only
```

## PyPI package artifacts

```bash
python tools/build_pypi_package.py --out-dir dist/pypi
python -m twine check dist/pypi/*
```

The first public upload should confirm that the `molevia` project name is available and that beta classifiers and package metadata are intentional.

## GitHub artifacts

Repository-oriented handoff ZIP:

```bash
python tools/make_github_upload_zip.py dist/Molevia_beta_2.1.0_github_upload.zip
```

Runtime-oriented release ZIP:

```bash
python tools/make_github_release_zip.py dist/Molevia_beta_2.1.0_runtime.zip
```

The GitHub upload ZIP keeps tests and development docs. The runtime release ZIP omits tests, development tools, large calculation logs, caches, build directories, and local profiling outputs.

## Native acceleration check

```bash
python tools/check_native_acceleration.py --require --benchmark
```

Set `MOLEVIA_DISABLE_NATIVE=1` to compare Python fallback behavior.

## Packaged runtime Help

`docs/` is the canonical documentation source. `molecule_editor/docs/` is generated from `docs/docs_manifest.toml` and contains only runtime Help topics. Do not maintain a second hand-edited documentation tree.

Refresh the generated Help tree with:

```bash
python tools/sync_packaged_docs.py
```

## Documentation inputs

`docs/docs_manifest.toml` is the only required-document list used by the source release. `tools/build_release.py` synchronizes runtime Help from canonical `docs/` before validating and packaging the tree; do not add a second hard-coded documentation list to the release script.

Audit the documentation structure with:

```bash
python tools/check_docs.py
```


## Dedicated Windows wheel launcher

Windows wheel builds compile `launcher/windows/MoleviaLauncher.cpp` via `tools/build_winpython_launcher.py`. The finished `Molevia.exe` is emitted by the custom setuptools `build_scripts` command and is therefore stored in the wheel `.data/scripts` area. `pip install` places it into the active Python environment's scripts install scheme. The launcher searches nearby directories for `pythonw.exe`, so WinPython product names and developer-machine absolute paths are not embedded.
