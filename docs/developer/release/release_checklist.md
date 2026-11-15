# Molevia beta release checklist

Before declaring a beta build, complete the following checklist.

- [ ] Update `APP_VERSION`, package metadata expectations, and version tests.
- [ ] Run `python -m compileall -q .`.
- [ ] Run `python tools/smoke_check.py`.
- [ ] Run `python tools/static_name_check.py molecule_editor`.
- [ ] Run `python tools/gui_refactor_check.py molecule_editor`.
- [ ] Run `python tools/sync_packaged_docs.py` and `python tools/check_docs.py`.
- [ ] Run `python tools/build_release.py --check-only`.
- [ ] Run the full pytest suite, split by file if the environment has a time limit.
- [ ] Confirm read-only/editable policy for result, crystal, and trajectory documents.
- [ ] Confirm settings migration can read old metadata without forcing unwanted structure overrides.
- [ ] Confirm `assets/icons/*/build/*.svg` remains in the source ZIP.
- [ ] Confirm `__pycache__`, `.pyc`, `.pytest_cache`, `dist/`, and `test_calculation_logs/` are excluded.
- [ ] Confirm Help menu topics open from manifest-generated packaged docs and no extra developer/history docs are packaged.
- [ ] Confirm shortcut registry has no duplicate default shortcuts.
- [ ] Confirm sample projects are present and lightweight.
- [ ] Inspect the GitHub source ZIP manifest and file list; verify Codex configuration, internal reports, profiling output, generated artifacts, and bulk scientific datasets are excluded.
- [ ] Confirm GitHub artifact sidecar manifests contain no absolute local workspace path.
- [ ] Inspect the repository diff intended for publication and confirm no credentials, machine-specific paths, or private user data are included.
- [ ] Confirm the public changelog, release notes, README version, package version, and GitHub artifact names agree.
- [ ] Publish known limitations with the release.

## Native extension policy

Native extensions remain optional. If native code changes, build and test the extension. If native code does not change, Python fallback must remain sufficient for the default test suite.
