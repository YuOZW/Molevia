# Molevia versioning

This document defines the current versioning rules. Public version history starts at beta 2.0.0 and is maintained in `../../releases/CHANGELOG.md` with per-release details beside it.

## Current release

- The application displays **beta 2.1.10**.
- The package version is **2.1.10**.
- Canonical values: `molecule_editor/version.py`

Molevia keeps a user-facing release channel (`alpha`, `beta`, later stable) separate from the numeric package version.

## Version fields

`molecule_editor/version.py` defines:

- `APP_VERSION` holds the numeric application and package version, currently `2.1.10`.
- `APP_RELEASE_CHANNEL`: current release channel, currently `beta`.
- `PACKAGE_VERSION`: numeric version used by distributions.
- `APP_VERSION_LABEL` holds the display form, currently `beta 2.1.10`.
- `VERSION_SLUG`: filename-safe release identifier.

Do not duplicate an independently maintained version constant in another module.

## Increment policy

- Patch versions identify maintenance releases within a release line.
- Minor or major increments identify intentional product/version transitions.
- A release-channel transition updates both the user-facing label and package metadata.

## Release update checklist

When advancing a public version:

1. Update the canonical version in `molecule_editor/version.py`.
2. Update tests or packaging metadata that intentionally assert the current release.
3. Add a summary to `../../releases/CHANGELOG.md` and a detail file under the matching major/minor directory, such as `../../releases/2.1/`.
4. Keep README and current documentation labels consistent with the canonical version.
5. Let packaging tools derive artifact filenames from `VERSION_SLUG` and `PACKAGE_VERSION`.

The public changelog deliberately starts at beta 2.0.0.
