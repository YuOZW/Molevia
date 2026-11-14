# GUI regression checklist

Use this checklist for manual Windows/Linux GUI validation before distributing a release ZIP.  Record results in `docs/developer/gui_regression_results_template.md` and keep screenshots or tracebacks next to the tested artifact when possible.

## 0. Test metadata

- Artifact name / SHA256:
- Molevia source folder:
- Python distribution and version:
- OS / GPU / display scaling:
- PySide6 / VTK / RDKit versions:
- Tester:
- Date:

## 1. Startup

1. Start Molevia from `python main.py`.
2. Confirm the main window opens without traceback.
3. Open **Help/About** and **Preferences**.
4. Close each dialog and confirm the application remains responsive.

Expected result: startup, Preferences, and About all open without missing imports or handler errors.

## 2. File loading and tree selection

1. Open `sample_project/others/water.xyz`.
2. Confirm the initial selected tab is **分子表示**.
3. Open a multi-structure file when available, then select another item in the left structure tree.
4. Manually switch to a non-molecule tab, then select another tree item.
5. Confirm the tab must not switch during tree selection changes.
6. Confirm coordinates and the displayed molecule update correctly.

Expected result: the displayed structure changes, but the current tab remains unchanged unless the user explicitly changes it.

## 3. Calculation and volume files

1. Open a representative Gaussian log.
2. Open an FCHK file and launch **分子軌道/密度解析**.
3. Toggle molecular orbital, electron density, and spin density modes.
4. Confirm interpolation display works and the initial isovalue differs appropriately by data type.
5. Open a Cube file and launch **Cube/ESP/表面解析**.
6. Run a small cube arithmetic or ESP preview operation.

Expected result: no traceback; computed/preview volume states are clearly labeled.

## 4. Program input/result workflows

1. Generate Gaussian input.
2. Generate xTB input and xcontrol when constraints are present.
3. Generate PSI4 input.
4. Generate LAMMPS data/input skeleton and confirm force-field warnings are visible.
5. Open representative xTB, PSI4, LAMMPS log, and LAMMPS dump files.
6. Open the unified result dashboard and copy the result table or CSV output.

Expected result: missing sections are shown as unavailable, not as crashes.

## 5. Remote jobs / Gaussian remote

1. Open the Job Dashboard.
2. Load or create a non-placeholder remote profile for a manual environment, or use a mock profile for non-production testing.
3. Preview Gaussian input and the submit script.
4. Confirm upload/submit/status/tail/cancel/download buttons have safe enabled/disabled states.
5. For a real cluster, submit a tiny Gaussian test job, tail the log, download results, and import the log.

Expected result: placeholder profiles cannot submit; real or mock profiles report clear status and diagnostics.

## 6. Molecule editing and Structure Builder

1. Toggle edit/build modes.
2. Open Structure Builder.
3. Confirm periodic-table stereochemical candidate buttons are smaller than functional-group candidate buttons.
4. Add a fragment, change an element, create/update a bond, then undo/redo.
5. Open the Gaussian constraint/scan editor from selected atoms.

Expected result: each committed edit creates one undo step; preview operations do not dirty history.

## 7. Crystal workflows

1. Open `sample_project/crystal/minimal.cif` or another small CIF.
2. Open the docked Interaction Explorer / Interaction dock.
3. Apply contact filters and select a row.
4. Confirm contact highlight appears and can be cleared.
5. Run motif search and packing comparison.
6. Open crystal metadata and read warnings dialogs.

Expected result: dock/table/3D highlight stay synchronized and no crystal action handler is missing.

## 8. Wheel and input interaction

1. Hover over every visible combo/spin/slider and scroll the mouse wheel.
2. Confirm combo/spin/slider values do not change by wheel alone.
3. Hover over the main molecule view and scroll.
4. Confirm MoleculeView wheel zoom is still active.

Expected result: wheel guard protects form controls without disabling 3D view zoom.

## 9. Export

1. Export a high-resolution image.
2. Export rotation frames to a temporary folder.
3. Export CSV from atoms/bonds/measurements/result/crystal tables when available.
4. Confirm generated files open in external tools.

Expected result: export paths are honored and no GUI action blocks indefinitely.

## 10. Final close / reload

1. Close the application.
2. Start it again.
3. Confirm preferences/schema migration did not corrupt settings.
4. Re-open one file from the previous session manually.

Expected result: shutdown and restart are clean.
