# External Hirshfeld reference

These fixtures contain the public acetic-acid example calculated externally by
OCC 0.9.7, commit `c9803d157`. Molevia consumes its triangulated surfaces and
checks its distance and area analysis against independent values.

The CIF is reproduced unchanged from chmpy's example at commit
`50c7ecbe092cf54c3b260e2a96b46af3e4befbe2`. chmpy declares GPLv3-or-later
for its code, with a separate notice for its marching-cubes code. Its upstream
license notice is included in `CHMPY_LICENSE.txt`. The CIF contains one
asymmetric acetic-acid molecule with the four
symmetry operations of space group 33. Original hydrogen coordinates are used.

Source locations

- https://github.com/peterspackman/chmpy/blob/50c7ecbe092cf54c3b260e2a96b46af3e4befbe2/src/chmpy/tests/test_files/acetic_acid.cif
- https://github.com/peterspackman/occ/releases/tag/v0.9.7
- https://github.com/peterspackman/occ/blob/v0.9.7/src/slater/promolecule.cpp
- https://github.com/peterspackman/occ/blob/v0.9.7/src/isosurface/isosurface.cpp
- https://github.com/peterspackman/occ/blob/v0.9.7/src/core/element.cpp

The molecule is the eight original asymmetric sites. The exterior contains all
symmetry images in shifts -3 through +3 whose nearest distance to a target atom
is at most 12 Å, excluding the target molecule. OCC uses spherical free-atom
Slater densities from its Thakkar table and the stockholder ratio isovalue 0.5.
The requested grid separations are 0.30 and 0.15 Å. The PLY comment records
separation in bohr, while the CLI argument and the adapted manifest use Å.

The surfaces contain 1,628 vertices/3,252 triangles and 6,596 vertices/13,188
triangles. Their areas are approximately 95.2850 and 95.6911 Å². The area change
is 0.43%. The largest change in a directed element-pair contribution is 0.44
percentage points. The adapter rounds mesh coordinates to float32 and records
reference measurements of those saved coordinates in `reference.json`.

OCC's independently computed nearest-nucleus `di` and `de` arrays are retained
as named VTP arrays. The maximum difference from a separate brute-force NumPy
evaluation is below 1.3e-5 Å. The test tolerance is 2e-5 Å to include rounding
in OCC's six-significant-digit ASCII PLY output. Molevia's centroid areas and
directed pair percentages agree with the brute-force report within 1e-9.

OCC's native `dnorm` minimizes normalized distance over atoms independently
from its nearest-nucleus `di`/`de`. The supplied R27 definition uses the radius
of each nearest nucleus. Both conventions are recorded. `OCC_dnorm` is retained
for inspection and the requested d_norm is independently evaluated from di/de
and the corresponding H/C/O radii 1.20/1.70/1.52 Å. Their maximum difference is
about 0.84, so equality with OCC's native `dnorm` is not an acceptance criterion.

To regenerate, download and extract the official Windows archive to an ignored
working directory, placing its `occ-0.9.7-windows-x86_64` folder there, and copy
`acetic_acid.cif` into that directory. The official archive SHA-256 is
`4e13a6c297e984936784aaf27feb477c71cfc88f6b6a89bd3087caddd9690cb8`.
Run these commands using the Python specified by AGENTS.md.

```powershell
& $PY tests/fixtures/crystal_r27/generate_occ_inputs.py test_calculation_logs/crystal_r27/reference
& $PY tests/fixtures/crystal_r27/build_occ_reference.py test_calculation_logs/crystal_r27/reference
& $PY -m pytest -q tests/test_crystal_hirshfeld_reference.py
```

The VTP files use ZLib compressed raw appended arrays to stay below the
repository's 200,000-byte per-fixture limit. They contain geometry, external
distances, scalar metadata, and the complete input declaration. The external
executable, raw PLY outputs, and intermediate XYZ clusters remain under the
ignored `test_calculation_logs/` directory.
