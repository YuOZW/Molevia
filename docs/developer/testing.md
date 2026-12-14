# Molevia test matrix

This matrix maps product areas to implementation modules, tests, fixtures, and manual checks. It is the canonical validation-routing reference for developers and automated agents.

## 1. Global quality gates

| Gate | Command | Required before release |
|---|---|---:|
| Syntax | `python -m compileall -q .` | Yes |
| Smoke | `python tools/smoke_check.py` | Yes |
| Static names | `python tools/static_name_check.py molecule_editor` | Yes |
| GUI refactor/static Qt | `python tools/gui_refactor_check.py molecule_editor` | Yes |
| Full tests | `python -m pytest -q` | Yes |
| Release tree | `python tools/build_release.py --check-only` | Yes |
| GUI smoke | `python -m pytest tests/gui_smoke -q` | Included in the full suite. Native viewport tests require a display and VTK rendering. |
| Startup boot profile | `QT_QPA_PLATFORM=offscreen python tools/profile_startup_boot.py` | Startup/import changes |
| Windows startup and first rendered frame | `python tools/measure_launch.py --imports --json launch.json` | Run on a desktop using the file association's interpreter. See [startup measurements](performance/startup.md). |
| Import profile | `python tools/profile_startup_imports.py --summary` | Startup/import changes |
| Outline rotation | `python tools/benchmark_outline.py --atoms 1000 --uncapped` | Changes to viewport rendering or interaction quality. Use a native desktop. |

On a Windows desktop, set `$env:QT_QPA_PLATFORM = "windows"` before running the full suite or the GUI smoke directory. Some test helpers default to `offscreen` when this variable is unset. For a headless check, use `offscreen` with `tests/gui_smoke/test_main_window_gui_smoke.py` and report native rendering as unverified.

For full native coverage, [build the C++ extension](performance/native_acceleration.md) and verify it with `python tools/check_native_acceleration.py --require`. The Gaussian title regression tests look for `major-cis_EQ.out` and `QP_minor_TS_energy.out` in `test_calculation_logs/` first, then in `sample_project/gaussian_output/`. Both locations are local and excluded from public packages.

### Outline performance

Use `tests/gui_smoke/test_gpu_molecule_outlines.py` to check the rendered pixels **while the mouse button is down**, camera movement, visibility, picking, transparency and export. Use `tools/benchmark_outline.py` separately for timing. It alternates outline off/on at the same camera poses, discards warmup frames and waits for GPU completion. It reports FPS from total elapsed time, median and p95 frame time, preview state and bond representation. Do not treat a hidden silhouette or a line preview as a full tube render.

Run once with normal display synchronization and again with `--uncapped` to check GPU headroom. Use `--xyz path/to/structure.xyz` for a local input, `--full-quality` to bypass large-scene preview or `--static` to orbit at rest quality. Use `--json-out` for frame timings. To time the previous visible silhouettes, set `MOLEVIA_OUTLINE_BACKEND=legacy` for a separate run with `--static` and a small molecule.

When changing the shader, check the [VTK glyph transform](https://github.com/Kitware/VTK/blob/v9.3.0/Rendering/OpenGL2/vtkOpenGLGlyph3DHelper.cxx) and the [OpenGL conservative depth contract](https://registry.khronos.org/OpenGL/extensions/ARB/ARB_conservative_depth.txt). Cover both camera projections and the near plane. Test the fallback on a driver without the optional depth extension when available.

## 2. Feature-to-test mapping

| Feature area | Key modules | Primary tests | Fixtures / docs |
|---|---|---|---|
| App startup and command-line files | `main.py`, `molecule_editor/app_startup.py`, `gui/main_window.py` | `test_startup_file_args.py`, `test_lazy_startup_imports.py`, `test_fast_startup.py`, `tests/gui_smoke/test_main_window_gui_smoke.py` | `docs/developer/performance/startup.md` |
| File dispatcher and readers | `core/document_io.py`, `io/reader_registry.py`, `io/file_dispatcher.py`, `core/molecule_io.py` | `test_structure_io.py`, `test_document_load_options.py`, `test_program_file_filters.py` | `tests/fixtures/manifest.json`, `sample_project/manifest.json` |
| Molecule model and annotations | `core/models.py`, `core/chem_annotations.py`, `core/document_capabilities.py` | `test_chem_annotations.py`, `test_document_capabilities.py` | `docs/reference/specification.md` |
| Selection and editing | `core/selection_components.py`, `core/edit_history.py`, `gui/molecule_view.py` | `test_selection_components.py`, `test_edit_history.py`, `test_fragment_attach.py` | `docs/reference/specification.md#6-mouse-and-selection-behavior` |
| Structure builder | `gui/structure_builder.py`, `gui/builder/*`, `core/fragment_*`, `core/valence_rules.py` | `test_builder_controller.py`, `test_builder_modes.py`, `test_fragment_library.py`, `test_priority5_builder_property_models.py` | `docs/developer/ux_targets.md` |
| Rendering and VTK compatibility | `gui/molecule_view.py`, `rendering/*` | `test_vtk_cell_array_compat.py`, `test_visual_preset_roundtrip.py`, GUI smoke | `docs/reference/specification.md#8-rendering-and-display-behavior` |
| Icons and tool layout | `gui/icon_registry.py`, `gui/calculation_browser/tool_sections.py` | `test_icon_registry_assets.py`, `test_icon_registry_qt.py`, `test_tool_area_layout_static.py` | `docs/reference/icons.md`, `docs/assets/icon_catalog.png` |
| Preferences and wheel guard | `core/preferences.py`, `gui/wheel_guard.py` | `test_preferences_roundtrip.py`, `test_hotfix8_orbital_and_wheel_static.py` | `docs/developer/release/wheel_guard.md` |
| Gaussian log/input/remote | `core/gaussian*`, `gui/calculation_setup*`, `core/remote_*` | `test_gaussian_input_writer.py`, `test_gaussian_stage5_analysis.py`, `test_gaussian_remote_workflow.py`, `test_priority3_gaussian_input_workflow.py` | `docs/user/tutorials/remote_gaussian.md` |
| xTB | `core/xtb*`, `gui/calculation_setup*` | `test_xtb_input_options.py`, `test_xtb_input_writer.py`, `test_xtb_results_reader.py` | `docs/user/tutorials/xtb_workflow.md` |
| PSI4 | `core/psi4*` | `test_psi4_input_writer.py`, `test_psi4_output_reader.py` | `docs/user/tutorials/psi4_workflow.md` |
| LAMMPS | `core/lammps*` | `test_lammps_data_writer.py`, `test_lammps_dump_reader.py`, `test_lammps_log_reader.py`, `test_lammps_input_writer.py` | `docs/user/tutorials/lammps_workflow.md` |
| Result dashboard | `core/calculation_results.py`, `gui/result_dashboard.py` | `test_result_dashboard_model.py`, `test_priority4_result_dashboard_trajectory.py` | `docs/reference/feature_matrix.md` |
| Trajectories | `core/trajectory_model.py`, `gui/trajectory_viewer.py` | `test_trajectory_model.py`, `test_lammps_dump_reader.py` | `docs/reference/specification.md#12-result-viewing-behavior` |
| FCHK/GTO/orbitals | `core/fchk.py`, `core/gto_*`, `core/orbital_grid.py` | `test_gto_basis.py`, `test_gto_eval_small.py`, `test_orbital_grid.py` | `docs/developer/ux_targets.md` |
| Cube/ESP/surfaces | `core/volumetric.py`, `core/cube_math.py`, `core/esp_grid.py`, `rendering/surface_colormap.py` | `test_cube_math.py`, `test_esp_grid.py`, `test_surface_colormap_model.py`, `test_priority6_volume_visualization.py` | `docs/user/tutorials/cube_esp_surface.md` |
| CIF reader and packing | `crystal/cif_reader.py`, `crystal/packing.py`, `crystal/display_ranges.py`, `crystal/seed_anchor.py` | `test_cif_stage8_integration.py`, `test_crystal_selected_complete_guards.py`, `test_cif_symmetry_codes.py` | `docs/user/tutorials/crystal_contacts.md` |
| Crystal contacts and motifs | `crystal/contacts.py`, `crystal/motifs.py`, `gui/crystal/*` | `test_contact_filters.py`, `test_crystal_interaction_explorer.py`, `test_motif_search.py`, `test_priority7_crystal_ux_models.py` | `docs/user/tutorials/crystal_contacts.md` |
| Crystal comparison/XRD/void | `crystal/xrd.py`, `crystal/void.py`, `crystal/packing_similarity.py` | `test_packing_similarity.py`, `test_powder_xrd_options.py`, `test_void_grid.py` | `docs/reference/feature_matrix.md` |
| Crystal geometry and publication comparison | `crystal/figure_geometry.py`, `crystal/structure_comparison.py`, `crystal/comparison_figure.py`, `crystal/figure_recipe.py` | `test_crystal_figure_geometry.py`, `test_crystal_structure_comparison.py`, `test_crystal_figure_recipe.py`, `tests/gui_smoke/test_crystal_comparison_d3.py` | `docs/user/tutorials/crystal_contacts.md` |
| External crystal fields | `crystal/external_field.py`, `crystal/scene_storage.py`, `gui/crystal_external_field_view.py` | `test_crystal_external_field.py`, `test_crystal_external_field_jobs.py`, `test_crystal_external_field_storage.py`, `tests/gui_smoke/test_crystal_external_field_actions.py`, `tests/gui_smoke/test_crystal_external_field_workflow.py` | `docs/user/tutorials/crystal_contacts.md` |
| External Hirshfeld surfaces and fingerprints | `crystal/hirshfeld.py`, `gui/crystal_hirshfeld.py`, `gui/crystal_figure_png.py` | `test_crystal_hirshfeld.py`, `test_crystal_hirshfeld_reference.py`, `tests/gui_smoke/test_crystal_hirshfeld_dialog.py`, `tests/gui_smoke/test_crystal_hirshfeld_workflow.py` | `tests/fixtures/crystal_r27/README.md` |
| Crystal energy, void channels, and coordination | `crystal/energy_framework.py`, `crystal/void_channels.py`, `crystal/periodic_connectivity.py`, `crystal/coordination.py` | `test_crystal_energy_reference.py`, `test_crystal_energy_framework.py`, `test_crystal_void_channels.py`, `test_crystal_coordination.py`, and the respective native workflow tests under `tests/gui_smoke/` | `docs/user/tutorials/crystal_contacts.md` |
| Remote jobs and schedulers | `core/remote_*`, `core/scheduler_*`, `gui/jobs/*` | `test_remote_jobs.py`, `test_remote_transport_mock.py`, `test_scheduler_pbs.py`, `test_scheduler_slurm.py`, `test_job_dashboard_model.py` | `docs/user/tutorials/remote_gaussian.md` |
| Help, About, and support diagnostics | `core/help_topics.py`, `core/system_information.py`, `core/support_diagnostics.py`, `gui/help_*`, `gui/about_dialog.py`, `gui/support_diagnostics_dialog.py` | `test_help_*`, `test_about_dialog_1_2_73.py`, `test_system_information_1_2_73.py`, `test_support_diagnostics_paths_1_2_74.py` | `docs/user/*`, `docs/developer/architecture.md#10-documentation-architecture` |
| Distribution and release | `tools/build_release.py`, `tools/package_windows.py`, `core/distribution.py` | `test_release_build_tool.py`, `test_release_manifest.py`, `test_priority8_distribution_quality.py` | `docs/developer/release/distribution.md` |
| Docs/spec conformance | `README.md`, `docs/docs_manifest.toml`, `docs/**` | `test_readme_currentness.py`, `test_ux_targets_docs.py`, `test_gui_regression_docs.py`, `test_codex_docs.py` | All docs |

## 3. Fixture policy

Small fixtures may live in `tests/fixtures/` when they are synthetic, generated, or clearly licensed for inclusion.  Add metadata to `tests/fixtures/manifest.json`:

```json
{
  "path": "tests/fixtures/example.xyz",
  "format": "XYZ",
  "purpose": "Reader regression for ...",
  "expected": {"atoms": 3},
  "source": "synthetic",
  "license": "project generated"
}
```

Large fixtures should not be committed into the source ZIP.  Provide a generator script or external acquisition instructions instead.

## 4. Manual coverage matrix

| Manual scenario | Why it matters |
|---|---|
| Start with no file | Validates basic GUI assembly and startup imports. |
| Start with file argument | Validates double-click/file-association path passing. |
| Open XYZ, CIF, Gaussian log, FCHK, Cube, LAMMPS dump | Covers main document families. |
| Switch document tree items repeatedly | Catches tab-state regressions. |
| Double-click atom and empty space | Catches selection component and clear-selection regressions. |
| CIF selected molecule completion near unit-cell boundary | Catches seed-anchor and cell-range regressions. |
| Open calculation setup and job dashboard | Catches lazy dialog import failures. |
| Open result dashboard / plot dialog | Catches matplotlib lazy import failures. |
| Export PNG | Catches rendering and high-quality export regressions. |
| Wheel over combo/spin/slider and MoleculeView | Catches wheel guard regressions. |
