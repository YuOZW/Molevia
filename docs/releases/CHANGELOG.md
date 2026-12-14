# Molevia public changelog

This public changelog begins with beta 2.0.0.

## beta 2.1.10 — 2026-12-14

- Ball-and-stick, CPK and VDW outlines now stay visible during rotation on supported OpenGL renderers. PNG exports scale the outlines with the image. See the [beta 2.1.10 release notes](2.1/2.1.10.md).

## beta 2.1.9 — 2026-12-13

- Reduced Windows startup work for empty windows and direct file opens. Fixed file loading on the GUI thread and a race that reset the selected tab. See the [beta 2.1.9 release notes](2.1/2.1.9.md).

## beta 2.1.8 — 2026-12-13

- Updated crystal ellipsoid rendering for VTK 9.7 and expanded local Gaussian regression coverage. See the [beta 2.1.8 release notes](2.1/2.1.8.md).

## beta 2.1.7 — 2026-12-13

- Reduced Windows handle use during file drop registration and corrected sample and ZIP packaging checks. See the [beta 2.1.7 release notes](2.1/2.1.7.md).

## beta 2.1.6 — 2026-12-13

- Added pytest-qt to the development dependencies for GUI tests. See the [beta 2.1.6 release notes](2.1/2.1.6.md).

## beta 2.1.5 — 2026-11-24

- Imports external intermolecular energy data and draws signed, scaled cylinders between periodic molecular images.
- Computes periodic probe accessibility, individual void volumes, and channel directions.
- Draws coordination polyhedra and periodic networks with editable ligand adoption and recorded bond evidence.

Details are in the [beta 2.1.5 release notes](2.1/2.1.5.md).

## beta 2.1.4 — 2026-11-24

- Displays externally calculated Hirshfeld surfaces with nearest-nucleus normalized contact distances and area-weighted fingerprints.
- Links selection between the 3D surface, fingerprint bins, and directed element pairs.
- Saves the analysis, selection, and provenance in crystal scenes and exports a combined publication figure with its caption.

Details are in the [beta 2.1.4 release notes](2.1/2.1.4.md).

## beta 2.1.3 — 2026-11-24

- Adds Cube grids and VTP isosurfaces as crystal figure layers with coordinate registration, units, and provenance.
- Embeds field data and appearance in saved crystal scenes. Publication exports retain the restored field layers and scalar legends.
- Shares scalar ranges and a common color legend between comparison panels with matching quantities and units.

Details are in the [beta 2.1.3 release notes](2.1/2.1.3.md).

## beta 2.1.2 — 2026-11-24

- Adds crystal centroid and plane measurements, herringbone geometry, projected twist, and configurable π and halogen candidate criteria.
- Adds proper rigid alignment, camera-linked crystal comparison, and two- to four-panel publication figures with a shared physical scale.
- Adds reproducible comparison scenes, caption drafts, component roles and occupancy filters, and reusable figure recipes with resumable batch output.

Details are in the [beta 2.1.2 release notes](2.1/2.1.2.md).

## beta 2.1.1 — 2026-11-24

- Adds saved crystal scenes and publication PNGs with physical dimensions, DPI, white or transparent backgrounds, and optional matching scene files.
- Adds crystal figure presets, per-instance styling and visibility, label placement, measurement annotations, and reversible presentation edits.
- Adds fractional packing bounds, direct-lattice and plane-normal views, complete-molecule neighborhoods, and cancellable packing and contact growth.
- Preserves CIF symmetry references, disorder assembly images, missing coordinates, and bond provenance. Distinguishes reported contacts from candidates and uses Cartesian ADP tensors for ellipsoid drawing.

Details are in the [beta 2.1.1 release notes](2.1/2.1.1.md).

## beta 2.1.0 — 2026-11-15

- Improves viewport image copying so visible molecular-orbital surfaces, force arrows, and other rendered overlays are included.
- Improves transparent image export to retain alpha and match opaque capture quality.
- Corrects crystal thermal-ellipsoid display and outlines during rotation, adds three-line ORTEP hatching for non-hydrogen atoms, and removes duplicate display controls.
- Fixes a Qt toolbar state warning during window state save and restore.
- Keeps packaged sample inputs small and documented for public source distribution.
- Updates release, packaging, and installation metadata for beta 2.1.0.

Details: [beta 2.1.0 release notes](2.1/2.1.0.md).

## beta 2.0.0 — 2026-11-14

- First public beta release of Molevia under the MIT License.
- Provides molecular editing and building, computational input workflows, calculation-result viewing, molecular orbital and volumetric visualization, and crystal-structure inspection.
- Includes optional native C++ acceleration with Python fallbacks, plus a curated set of small public sample files.
- Adds public-facing installation, workflow, reference, and contributor documentation.

Details: [beta 2.0.0 release notes](2.0/2.0.0.md).
