# Startup performance and lazy-loading policy

This document describes the current startup architecture and measurement approach.

## Startup principle

Empty startup should construct only what is required to show the application shell. Heavy parsers, VTK/QVTK resources, optional scientific libraries, calculation dialogs and analysis panels should be imported or constructed on first use unless a startup-file workflow requires them.

## What may be loaded during initial window assembly

- PySide6 modules required for the application shell.
- MainWindow assembly and lightweight controllers.
- Application settings, action definitions, shortcut/icon metadata and lightweight status widgets.
- Small standard-library/core modules that do not pull VTK/SciPy/heavy parser stacks transitively.

## What should remain lazy

- QVTK/OpenGL viewport initialization when no molecular scene is required yet.
- VTK-heavy rendering modules not needed for first show.
- Calculation setup/result dialogs.
- Structure Builder and optional analysis dialogs.
- SciPy/RDKit/spglib/gemmi paths unless the selected file/workflow needs them.
- Heavy FCHK fields, Gaussian result sections and nonselected CIF block payloads.

A local import is appropriate when it represents a real optional/startup boundary. Do not use local imports only to conceal a circular dependency.

## Current file-open staging

### FCHK

`core/fchk.py` supports geometry-first reading and indexes heavy fields for deferred resolution. MO coefficients, density matrices and other large arrays should not be materialized until the requested analysis needs them.

### Gaussian log

The Gaussian parser uses job indexing and shared job/frame metadata to avoid whole-job rescans for each structure. Large/lazy payloads remain deferred where supported.

### CIF

CIF loading avoids doing every analysis at initial open. Nonselected block conversion and expensive crystal analyses are deferred until required by the current display or user request.

### Trajectories / large structures

Shared topology, lazy coordinate frames, preview LOD and deferred enrichment are used where the reader/display path supports them. The goal is first visual response before optional full-quality enrichment.

## QVTK prewarming

Startup-file workflows may prewarm the QVTK viewport according to the startup policy while parsing is in progress. Empty startup remains lightweight and should not create QVTK/OpenGL resources solely for speculative prewarming.

## Startup tracing

Detailed startup spans are opt-in through:

```powershell
$env:MOLEVIA_STARTUP_TRACE="1"
```

`molecule_editor.core.startup_trace` records startup marks, durations and nested spans only when enabled.

Primary tools:

```powershell
python tools/profile_startup.py --summary
python tools/profile_startup_imports.py --summary
python tools/profile_startup_suite.py
```

`tools/profile_startup.py` can measure startup-file loading, background enrichment and requested full-quality completion separately. Use the profiler options rather than adding unconditional logging to startup code.

## Startup regression interpretation

Measure at least these milestones separately:

- Python/process import startup.
- MainWindow construction.
- first show / event-loop readiness.
- startup-file parse completion.
- first visual display.
- background enrichment completion when requested.
- full-quality render completion when requested.

A faster parser is not a startup improvement if it causes earlier import of a heavier GUI/scientific stack. Likewise, a fast first visual should not be confused with completion of all optional enrichment.

## Development rules

- Keep tracing disabled by default and cheap when disabled.
- Avoid module-level imports that pull VTK/SciPy/large optional stacks into empty startup.
- Do not eagerly construct hidden tabs/dialogs solely to make later interaction marginally faster.
- Prefer cache/index reuse to rescanning the same source file.
- When adding a startup optimization, preserve the complete result when the user explicitly requests the deferred feature.
