# Molevia sample project

This directory contains a small set of generic inputs for trying Molevia. Only the files listed in `manifest.json` are part of the public source tree. Larger Gaussian, FCHK, Cube, and GRRM collections used for local evaluation are intentionally kept outside public uploads.

## Included examples

| Path | Format and purpose |
| --- | --- |
| `crystal/minimal.cif` | Tiny CIF example for opening a crystal structure. |
| `gaussian_gjf/water_remote.gjf` | Water molecule Gaussian input example. Opening the file does not run Gaussian. |
| `lammps/` | Minimal input, log, and trajectory files for format inspection. |
| `others/water.xyz` | Small water molecule structure for editing and display. |
| `psi4/water.dat` | Water molecule PSI4 input example. |
| `xtb/` | Small water structure and example xTB log. |

Open a sample from **File > Open**. See [`manifest.json`](manifest.json) for the public sample index. These examples are for software workflow demonstration; they do not establish scientific validation.
