# External CE-HF energy reference

This fixture uses the same public acetic-acid CIF as R27. Its source,
upstream commit, attribution and license notice are in
[`../crystal_r27/README.md`](../crystal_r27/README.md).
The CIF bytes and SHA-256 are unchanged.

OCC 0.9.7, commit `c9803d157`, calculated CE-HF intermolecular pair energies
externally. It used the original CIF coordinates, neutral singlet monomer,
HF/3-21G densities and a 4 Å nearest-atom neighbor cutoff. Hydrogen-bond
normalization was disabled. There are 14 directed neighbor pairs in seven
symmetry classes. The energies are signed kJ/mol with attraction negative.
OCC reports electrostatic, exchange, repulsion, polarization, dispersion and
total terms. Its CE-HF total includes model scaling factors, so its value is
preserved directly from the external output.

The strongest pair has total energy -43.26105348317411 kJ/mol and the repulsion
term is +125.79047723374116 kJ/mol. These are numerical calculations for this
fixture and configuration. They are not a converged bulk lattice-energy
benchmark. The original H positions also differ from common normalized
hydrogen geometries used in published CE calculations.

`occ_ce_hf_pairs.json` retains the native OCC pair table and exact values.
`acetic_ce_hf.energy.json` is the import adapter format. `reference.json`
records independently reconstructed Cartesian atom positions and nuclear
centroids for each endpoint. The adapter uses Gemmi to match each native OCC
unit-cell atom and shift to a source CIF site, symmetry operation and integer
shift. Operation indices follow Molevia's canonical ordering, obtained from
its CIF reader; numerical coordinate reconstruction uses native OCC and Gemmi
data independently. It corrects the wrapped H1 position to form the complete original
molecule. The test tolerance for endpoint centroids is 1e-10 Å because both
derive from the same numerical CIF coordinates. Energy values must survive
the JSON adapter exactly.

Download the official Windows binary from
https://github.com/peterspackman/occ/releases/tag/v0.9.7 and extract it into the
ignored `test_calculation_logs/crystal_r27/reference/` directory. Its archive
SHA-256 is recorded with the R27 fixture. The native binary and its basis data
remain external test tools.

Regenerate from the repository root with the AGENTS.md Python.

```powershell
$energyWork = "test_calculation_logs/crystal_r28/reference"
New-Item -ItemType Directory -Force -Path $energyWork | Out-Null
Copy-Item tests/fixtures/crystal_r28/acetic_acid.cif $energyWork
$occRoot = (Resolve-Path "test_calculation_logs/crystal_r27/reference/occ-0.9.7-windows-x86_64").Path
$env:OCC_DATA_PATH = Join-Path $occRoot "share/occ"
$env:OCC_BASIS_PATH = Join-Path $occRoot "share/occ/basis"
Push-Location $energyWork
try {
    & (Join-Path $occRoot "bin/occ.exe") elat acetic_acid.cif --model ce-hf --radius 4 --radius-increment 4 --all-pairs --json acetic_ce_hf.json
}
finally {
    Pop-Location
}
& $PY tests/fixtures/crystal_r28/build_occ_energy_reference.py $energyWork
& $PY -m pytest -q tests/test_crystal_energy_reference.py
```

Implementation and numerical model references

- https://github.com/peterspackman/occ/tree/v0.9.7/src/interaction
- https://github.com/peterspackman/occ/releases/tag/v0.9.7
- https://doi.org/10.1107/S205252061700848X

The JSON energies and derived reports are project-generated numerical output
from the attributed public input. No external executable or source code is
included in this fixture.
