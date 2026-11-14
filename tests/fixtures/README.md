# Test fixtures

This directory holds metadata for regression fixtures used by Molevia tests.

Small canonical regression fixtures live under `tests/fixtures/` so source release archives remain self-contained. Legacy or large local-only calculation outputs may still live in the project-level `test_calculation_logs/` directory, but they must not be required by default tests unless explicitly included. `manifest.json` indexes available fixtures and records future fixture classes needed for the GaussView/Chemcraft/Mercury-level UX roadmap.

## Rules for adding fixtures

1. Prefer small, non-proprietary files.
2. Keep large Gaussian/FCHK/CIF examples out of the repository unless they are essential and compressed size is acceptable.
3. Every fixture should declare a purpose, format, and category in `manifest.json`.
4. If a fixture documents a known limitation, set its status to `planned` until a minimal file is added.
5. Parser tests should assert stable facts such as atom count, bond count, energy count, cell parameters, or metadata keys.

## 1.1.94 real-file regression policy

Molevia 1.1.94 expands the fixture set from a small parser smoke set to a compact real-file regression suite.  The available fixtures remain synthetic or project-created so they can be shipped in the source release without licensing ambiguity.

The suite intentionally distinguishes between two classes of files:

- **release fixtures** under `tests/fixtures/`: small Gaussian, FCHK, Cube, CIF, trajectory, SDF, Molden, ORCA, Q-Chem, CP2K, xTB, PSI4, and LAMMPS files that are safe to run in default pytest.
- **external heavy corpora** such as 50+ Gaussian logs, 50+ CIFs, and 20+ FCHK/Cube files.  These belong outside the source ZIP, typically under `test_calculation_logs/` or a user-provided path, and must be opt-in.

Every available fixture in `manifest.json` should state whether it is `loadable`, whether it is included in release archives through `release_include`, and which UX roadmap class it covers through `roadmap_class`.  Default regression tests must remain fast and deterministic; performance or very large-file tests should use generated data from `tools/generate_synthetic_fixtures.py` or explicit local paths.
