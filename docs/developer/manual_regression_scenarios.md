# Manual regression scenarios

Use this document when a maintainer or human tester needs a concise manual pass/fail script. The full checklist remains `docs/developer/gui_regression_checklist.md`.

## 1. Startup and file argument

1. Run `python main.py`.
2. Confirm the main window appears with menu, toolbar, MoleculeView, tree area, tabs, and lower-left tool view.
3. Close and run `python main.py sample_project/others/water.xyz`.
4. Confirm water loads through the normal document tree path.

## 2. Basic molecule editing

1. Open `sample_project/others/water.xyz`.
2. Left-click an atom and confirm highlight.
3. Double-left-click an atom and confirm all atoms in that connected molecule are selected.
4. Double-left-click empty space and confirm selection clears.
5. Change element, bond order, bond length, angle, and dihedral on a small editable molecule.
6. Confirm Undo/Redo restores geometry and selection state as expected.

## 3. CIF selected molecule completion

1. Open a CIF fixture with a molecule crossing a unit-cell boundary.
2. Select an atom near the boundary.
3. Run “選択分子を全体表示”.
4. Confirm the completed molecule is the one containing the selected visible atom.
5. Confirm the unit-cell frame remains the selected atom's unit cell, not the molecule's external bounding range.
6. Try a known infinite chain/network fixture and confirm the operation stops with a warning rather than hanging.

## 4. Tool view layout

1. Open a normal molecule and inspect the lower-left tool view.
2. Confirm common edit/calculation actions are visible near the top.
3. Confirm low-frequency actions are in collapsible sections.
4. Open a CIF and confirm crystal-specific groups replace or augment normal molecule groups.
5. Expand and collapse sections without triggering feature actions.

## 5. Calculation and result dialogs

1. Open calculation setup.
2. Switch Gaussian, xTB, PSI4, LAMMPS, remote/result-related tabs where present.
3. Generate/save a preview input for a small molecule if available.
4. Open Job Dashboard and Result Dashboard.
5. Confirm missing optional programs are reported as warnings, not crashes.

## 6. Volume and rendering

1. Open a cube file or FCHK fixture where available.
2. Show an isosurface or orbital preview.
3. Toggle style/color/outline/axis settings.
4. Export PNG and transparent PNG.
5. Confirm no VTK deprecation warning for normal `vtkCellArray.SetCells` usage appears in the test log.

## 7. Wheel guard

1. Hover over combo boxes, spin boxes, double spin boxes, and sliders in tool panels.
2. Use the mouse wheel and confirm values do not change unintentionally.
3. Hover over MoleculeView and confirm wheel zoom still works.

## 8. Documentation/release sanity

1. Run all standard tests.
2. Run `python tools/build_release.py --check-only`.
3. Confirm `README.md`, `docs/reference/specification.md`, `docs/developer/architecture.md`, and `docs/developer/testing.md` are present in the release tree.
