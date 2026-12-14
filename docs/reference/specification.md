# Molevia product specification

This document is the user-visible behavior contract for Molevia. It helps contributors and testers understand expected behavior consistently.

## 1. Product goal

Molevia is a desktop molecular workbench with three target personas:

| Area | Target UX | Practical meaning in Molevia |
|---|---|---|
| Molecular editor | GaussView-like | Fast atom/bond editing, fragment construction, Gaussian-style input setup, geometry cleanup, constraints, and safe undo/redo. |
| Molecular viewer | Chemcraft-like | Results can be inspected as structures, tables, plots, trajectories, orbitals, cube grids, ESP surfaces, and exports. |
| Molecular-crystal viewer | Mercury-like | CIF structures can be inspected as asymmetric units, unit cells, packing shells, contacts, motifs, comparison reports, and crystallographic visual aids. |

The current code base contains many foundations that are intentionally conservative.  A feature marked as a foundation or provisional in `docs/reference/feature_matrix.md` should be tested for stability and clear failure behavior, not for complete commercial-product parity.

## 2. Application entry points

### 2.1 Supported commands

```bash
python main.py
python main.py path/to/file.xyz
python main.py path/to/a.cif path/to/b.cube
python molecular_editor.py
```

`main.py` is the primary entry point.  `molecular_editor.py` is a compatibility entry point.  File paths passed as command-line arguments must be opened through the same loader path as normal File > Open operations.  Qt arguments such as `-platform` must not be treated as file paths.

### 2.2 File association policy

Molevia itself only needs to support receiving file paths as startup arguments.  It must not require Windows registry registration code to function.  External packaging or the user may associate file extensions with a launcher script, but registry registration is outside the required application behavior.

## 3. Runtime and optional dependency behavior

Molevia must start in a normal runtime environment containing PySide6 and VTK.  In dependency-light CI, non-GUI tests should still run where possible and GUI tests should skip cleanly.

Optional or heavy modules should be imported only when the corresponding feature is used:

| Module family | Expected import timing |
|---|---|
| PySide6 | Application shell creation. |
| NumPy / minimal VTK view | First operation requiring arrays or 3D rendering. With the default settings an empty window defers both. A startup file can initialize the viewport while the worker reads the structure. |
| matplotlib | First plot/dialog that needs it. |
| RDKit | Structure cleaning, SMARTS, rich MOL/SDF/PDB/MOL2 workflows. |
| gemmi / spglib | CIF/mmCIF and crystallographic symmetry workflows. |
| scipy spatial helpers | Bond inference and numeric analysis that requires them. |
| Gaussian/FCHK/Cube heavy parsers | File open or calculation/result workflow that uses them. |
| crystal packing/contact/XRD/void modules | CIF/crystal workflow only. |
| remote/job transport modules | Remote/job dashboard workflow only. |

If an optional dependency is unavailable, user-facing behavior should be a diagnostic message or skipped test, not a process crash.

## 4. Document model and capabilities

Molevia distinguishes editable molecules, read-only calculation results, read-only crystal documents, volumetric data, trajectories, and overlays.  Editing commands must check document capabilities before mutating geometry.

| Document type | Editing expectation |
|---|---|
| Calculation input, single-structure XYZ/MOL/SDF/PDB/MOL2, or extracted CIF fragment | Editable unless explicitly marked read-only. |
| Calculation log/output document | Read-only by default; can be exported or copied to an editable molecule where supported. |
| CIF/crystal document | Read-only in crystal mode; extraction/copy creates an editable normal molecule. |
| Cube/FCHK volumetric document | Geometry/result visualization; volume grids are not normal molecule edits. |
| Overlay/comparison document | Read-only visualization unless explicitly extracted. |

## 5. Core GUI invariants

1. Loading a file must not unexpectedly switch the user away from the active meaningful tab except where the operation explicitly opens a result/structure view.
2. Selecting items in the document tree must update the current document/structure without losing display state unnecessarily.
3. Combo boxes, spin boxes, double spin boxes, and sliders in normal tool panels should ignore accidental mouse-wheel edits unless a widget opts in.  MoleculeView wheel zoom must remain enabled.
4. Icon-only buttons must have tooltips, status tips, and accessible names where available.
5. Dangerous operations such as delete, stop, submit, and clear-all should not rely on icon-only affordances in final user-facing dialogs.
6. GUI exceptions should be converted to concise diagnostics with copyable detail when possible.
7. Long or large data operations should provide bounded work, cancellation or guardrails, and clear warnings for large files.
8. Standard file Open and Save As dialogs share the last successfully selected file directory across operations and application restarts. Cancelling a dialog does not update the history, and directory-picker workflows do not overwrite it.

## 6. Mouse and selection behavior

| Operation | Expected behavior |
|---|---|
| Left click atom | Select/toggle atom according to current mode and modifier policy. |
| Double left click atom | Select the connected component containing the clicked atom.  If the structure has multiple disconnected parts, only the clicked part is selected.  In PBC/CIF views, only the currently visible atoms are considered; selection must not expand periodic images. |
| Double left click empty space | Clear selection. |
| Ctrl + left drag | Rectangle selection. |
| Alt + left drag | Lasso selection. |
| Right drag | Camera/view rotation. |
| Alt + right drag | Rotate selected atoms. |
| Alt + middle/wheel drag | Translate selected atoms. |
| Mouse wheel over MoleculeView | Zoom view. |
| Delete | Delete selected atoms when document capabilities allow geometry edits. |

If future shortcuts change, tests and this table must be updated together.

## 7. Molecular editing behavior

### 7.1 General edit safety

- A committed user operation should create one undo record and clear redo.
- Preview operations must not dirty undo history until committed.
- Cancel must restore the pre-dialog geometry.
- Read-only documents must disable or reject geometry edits without mutation.
- Metadata stored in `Molecule.metadata` must not be discarded unless a format explicitly cannot preserve it and the user is warned.

### 7.2 Structure building and fragments

- Element changes, bond creation/change, hydrogen add/remove, and fragment attachment should use shared valence/H-removal planning where available.
- Fragment attachment should identify anchor atoms and leaving hydrogens explicitly.
- Invalid valence, missing anchor, collision, or unsupported element conditions should be diagnostics/warnings rather than silent geometry corruption.

### 7.3 Geometry cleanup

- RDKit-based cleaning is an enhancement and must fall back or warn when unsupported elements/metals/large structures cannot be processed.
- Internal quick cleaning should remain deterministic and bounded.
- Frozen/selected atom constraints should be respected where that workflow claims support.

## 8. Rendering and display behavior

Molecule rendering should use batched VTK structures where possible rather than per-atom actors for common atom displays.  The display must handle large but bounded molecules up to the configured limit without unbounded actor growth.

Supported display concepts include:

- CPK, ball-stick, VDW, and line models.
- Element colors through color presets.
- Material/lighting through style presets.
- Labels, axes, outline enhancement, cell overlays, contact overlays, and high-quality export presets.
- PNG export, transparent background export, and image-copy workflows.

On supported OpenGL renderers, outline enhancement stays visible during camera movement for ball-and-stick, CPK and VDW. Ball-and-stick outlines the spheres and tube bonds. Space-filling models use a slightly wider sphere contour. The same surface supplies colour, opacity and depth. The normal large-scene preview may still substitute lines for bonds. Separate thermal ellipsoid silhouettes and the legacy backend retain their interaction policy.

VTK compatibility wrappers such as `rendering/vtk_cells.py` should be used instead of deprecated direct VTK APIs when available.

## 9. File formats and readers

The reader dispatcher maps extensions to reader modules without importing all readers at startup.  Adding a new reader should include the extension mapping, fixtures, expected diagnostics, and tests.

| Format family | Expected behavior |
|---|---|
| XYZ | Single-frame files load as editable molecules; multi-frame files load as read-only frame documents. Selecting a multi-frame file root can show all frames as consecutive XYZ text; an explicit editable set copy supports membership changes and XYZ export. |
| MOL/SDF/MOL2/PDB | Single-structure MOL/SDF/MOL2/PDB files load as editable molecules; multi-record SDF files load as read-only molecule documents. |
| CIF | Read-only crystal mode with cell/symmetry/packing metadata. |
| Gaussian log/out | Read-only calculation result tree and summaries. |
| Gaussian com/gjf | Gaussian input geometry/options where implemented. |
| GRRM17 com/log/out | GRRM17 input geometry/directives and the records contained in one selected result file. EQ/TS/DC/PT lists, MIN/SADDLE iterations, and LUPINP/LUPOUT node logs are read-only calculation records; no sibling files are collected automatically. |
| FCHK/FCH | Geometry, basis/MO metadata, and orbital/density grid generation where available. |
| Cube/Cub | Volumetric grid with geometry and scalar field display. |
| xTB/PSI4/LAMMPS outputs | Program-specific result summaries where parser support exists. |
| Molden | Interchange/result visualization where implemented. |

Unsupported or partially supported format features must produce diagnostics or documented limitations rather than silent misinterpretation.

Calculation input/setup behavior: when a supported Gaussian or GRRM17 input/result document is selected, **Calculate setup** reuses its selected structure and restores available calculation settings. Input files retain their parsed settings; logs are marked as partial restoration because options absent from the selected file are not invented.

## 10. CIF and crystal behavior

### 10.1 Crystal document invariants

- CIF documents are read-only in crystal mode.
- Unit-cell display and packing display must preserve crystallographic metadata.
- Editing requires extraction into a normal molecule.
- Occupancy, disorder, ADP, special positions, and symmetry metadata should be kept in metadata and exposed through diagnostics where available.

### 10.2 Selected molecule completion

The operation known as “選択分子を全体表示” must:

1. Use the selected visible atom as the seed.
2. Complete the finite connected molecular component containing that seed.
3. Keep the displayed unit-cell frame anchored to the unit cell that contained the selected visible atom; completion search ranges and display cell ranges are separate concepts.
4. Avoid broad unconditional neighbor expansion.
5. Detect likely infinite connected structures such as coordination polymers or covalent networks and stop with a clear warning.
6. Cap atom counts/work items to avoid unbounded execution.

### 10.3 Asymmetric-unit molecule completion and broad-neighborhood features

Features that previously expanded wide neighborhoods should prefer bounded, seed/component-aware workflows.  If a feature needs a broad packing shell, it must include maximum shell/range/atom guards and must not repeatedly scan all atoms for each component when an index map can be reused.

### 10.4 Crystal figures and saved scenes

- A crystal figure can override rendering by source site or visible atom image, molecule, or disorder assembly. Figure visibility, style, hydrogen policy, label placement, and measurements do not modify the source CIF. Figure presets and changes to the presentation have their own undo and redo history.
- The crystal figure presets create a labeled molecular figure, an axis-aligned packing view, a contact view, or a neighborhood that distinguishes the central molecule from its surroundings. Crystal-contact records retain their origin. A reported contact and a geometric candidate have separate labels and drawing styles.
- Fractional packing bounds are lower-inclusive and upper-exclusive. Complete-molecule modes can test the geometric centroid, any atom, or all atoms. The centroid uses source non-hydrogen atoms and falls back to all source atoms when required. The atom-only mode can show a finite portion of a periodic network.
- Crystallographic camera controls use direct-lattice `[uvw]` or reciprocal-lattice `(hkl)` directions. They preserve the selected side, orthographic camera, and scale. The two directions can differ in an oblique cell.
- A `.molevia-scene` file contains an embedded crystal and the actual displayed atoms, bonds, and presentation. Loading a scene uses the saved connectivity and camera. Changes or missing files at the source path are reported without substituting sites. An editable extracted structure can be saved with its current coordinates and bond changes.
- The publication PNG action uses the current view, including visible labels, measurements, cell, axes, and contacts. It supports white and transparent backgrounds, physical dimensions, DPI, and margins. The optional scene sidecar represents the same captured state.

### 10.5 Crystal geometry and comparison figures

- Geometry annotations store display-image IDs, definitions and units. Least-squares plane comparisons report the angle, centroid separation, component normal to the first plane and in-plane offset. Degenerate plane or twist inputs are undefined.
- Rigid fits use proper rotations. Correspondence, fit and evaluation subsets and weights, the transform, and both RMSDs are recorded together. The source structures retain their original coordinates.
- A `.molevia-comparison` file embeds two to four crystal scenes and saves their order, cameras, common physical scale or independent fit, optional alignment, and caption edits. PNG export combines the saved panel views and shared legend. The accompanying comparison and caption describe the same output.
- Component roles and occupancy are display rules. A `.molevia-recipe` records reusable presentation and export settings. Applying a recipe reports unresolved and ambiguous atom references. Batch export retains verified successful outputs on retry.

### 10.6 External crystal fields and isosurfaces

- Gaussian Cube grids and VTP polygonal surfaces are attached as crystal figure layers. Source and canonical units, quantity, source hash, target identity, provenance, source geometry, and the resolved Cartesian transform are persisted. Unknown coordinate registration leaves the layer inspectable and suppresses its surface.
- The Cube grid uses the file's axis vectors and last-axis-fastest scalar order, including oblique bases. The surface is extracted in grid-index space and transformed to Cartesian Å. VTP surfaces preserve their supplied geometry and available point scalars.
- Crystal scenes embed external field data and display settings. Loading checks source and target identity and reports unavailable or changed sources while recovering the saved layer. A comparison can store one scalar range and color map per shared quantity and unit.

### 10.7 External Hirshfeld surfaces and fingerprints

- A Hirshfeld layer requires an external triangle mesh declared as the 0.5 promolecule-to-procrystal ratio, with a matching CIF identity, cell, selected atom images, and calculation provenance. The declaration records the density model, source, software, version, resolution, and atom policies. Molevia analyzes the imported surface and preserves the embedded source geometry.
- Surface vertices carry nearest inside and outside nucleus distances and a normalized distance derived from the radii of those same nuclei. Fingerprints use distances at triangle centroids weighted by triangle areas. Directed element-pair percentages use all triangle areas as their denominator. Missing normalized distances, unclassified area, and area outside the bin extent are recorded.
- Saved scenes retain atom-image correspondence, calculation and display settings, fingerprint bins, area contributions, selection, and camera. Publication PNGs include the rendered surface and fingerprint. Matching normalized distance definitions and radii can share a comparison color scale.

### 10.8 Crystal energy, periodic voids, and coordination

- Energy JSON records identify the CIF and both molecular images. The importer records their constituent source sites, symmetry operations, integer shifts, and centroids. The signed display unit is kJ/mol. The cylinder radius uses the absolute signed energy and the selected scale. Duplicate and conflicting data, missing values, and hidden values have distinct inspection states.
- Probe-center accessibility uses periodic Cartesian distances from source crystal atom images. Six-face connectivity classifies each free-voxel component by its independent winding directions. Volumes are voxel counts times the unit-cell voxel volume. Excluding source sites from analysis is an explicit condition.
- Coordination uses selected source images, CIF-reported bonds, and enabled distance candidates. Faces, edge geometry, ligand evidence, quotient graph shifts, periodic direction basis, and bounded display expansion are persisted. Finite seam-crossing components and periodically connected networks are distinguished by cycle translations.
- Analysis layers embed their data in the existing scene and comparison formats. Publication captions use the captured analysis, its display settings, and any shared energy scale.

## 11. Calculation setup and remote/job behavior

Molevia contains input setup foundations for Gaussian, GRRM17, xTB, PSI4, and LAMMPS.

- Gaussian local execution is not the standard UX target; Gaussian is primarily a remote/input/result workflow.
- GRRM17 supports validated input generation for SC-AFIR, MC-AFIR, DS-AFIR, and conventional job headers. It reads the structures and metadata present in one selected GRRM input/result file, including `*_LUPINP.log` and `*LUPOUT*.log`; GRRM execution remains user-managed because it depends on the licensed GRRM/external-QM environment.
- xTB may be local or remote depending on profile and vendor placement.
- PSI4 and LAMMPS input/result support should stay program-specific and not pretend unsupported calculations are executable.
- Remote profiles must not store passwords/passphrases or log secrets.
- Mock transports must remain available for tests.
- Submit previews and generated scripts must quote paths safely and show what will be uploaded/run.

## 12. Result viewing behavior

Result dashboards should present missing data as “not detected” or equivalent, not as crashes or misleading zeros.  Result workflows should include export paths where implemented and must avoid reading huge trajectories/grids fully into memory when lazy/indexed workflows exist.

Key result areas:

- Energy and optimization timeline.
- Frequency and spectra tables/plots.
- Gaussian TD-DFT absorption spectra default to an Energy/eV x axis and may switch to Wavelength/nm for display; Gaussian broadening parameters remain defined in the energy domain when wavelength display is selected.
- Charge, WBO, dipole, thermo summaries.
- Trajectory model/viewer with frame slider and bounded updates.
- Orbital/density/cube/ESP grid manager foundations.
- Cube arithmetic and slice/contour/surface-color-map foundations.

## 13. Tool view behavior

The left-bottom tool view is grouped by task type and should keep common actions visible while hiding lower-frequency actions in collapsible sections.  Button handlers must continue to call existing feature handlers; layout changes should not change business logic.

## 14. Icon behavior

All icons should be resolved through `molecule_editor.gui.icon_registry`.  Direct scattered `setIcon()` calls are discouraged unless justified by a very local widget.  Every registered icon should have a light-theme SVG asset or a safe fallback.

## 15. Startup performance behavior

The application should avoid importing heavy feature families at startup when the feature is not visible or used.  Startup regressions should be investigated with:

```bash
python tools/profile_startup_imports.py --summary
QT_QPA_PLATFORM=offscreen python tools/profile_startup_boot.py
```

Heavy modules may still appear at startup if MoleculeView requires them for the initial visible 3D canvas; do not remove required imports blindly.  Optimize only with tests that open the affected feature afterward.

## 16. Test and release contract

Every release candidate should pass:

```bash
python -m compileall -q .
python tools/smoke_check.py
python tools/static_name_check.py molecule_editor
python tools/gui_refactor_check.py molecule_editor
python -m pytest -q
python tools/build_release.py --check-only
```

When GUI dependencies exist:

```bash
QT_QPA_PLATFORM=offscreen python -m pytest tests/gui_smoke -q
```

Windows user-facing releases also require manual GUI regression using `docs/developer/gui_regression_checklist.md` and recording results in `docs/developer/gui_regression_results_template.md`.

## 17. Non-goals and explicit limitations

- Do not bundle commercial software such as Gaussian.
- Do not store SSH passwords or passphrases.
- Do not implement Windows registry file associations as a required application feature.
- Do not make CIF crystal documents directly editable in-place; use extraction workflows.
- Do not claim exact cubegen parity for all basis conventions unless tests compare against trusted cube fixtures.
- Do not make large/heavy tests run by default unless they are explicitly lightweight smoke tests.
