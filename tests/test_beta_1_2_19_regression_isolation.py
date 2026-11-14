from __future__ import annotations

from pathlib import Path

from molecule_editor.core.real_file_regression import (
    available_regression_fixtures,
    smoke_load_regression_fixture,
)
from molecule_editor.core.molecule_io import read_structure_file

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "tests" / "fixtures" / "manifest.json"


def test_cif_startup_remains_lazy_but_regression_smoke_resolves_expected_diagnostics() -> None:
    path = ROOT / "tests" / "fixtures" / "crystal" / "disorder_adp.cif"
    molecule = read_structure_file(str(path))[0]
    crystal = molecule.metadata["crystal_structure"]
    assert crystal.metadata.get("cif_diagnostics_pending") is True
    assert not crystal.metadata.get("cif_diagnostics")

    entry = {item.id: item for item in available_regression_fixtures(MANIFEST)}["cif_disorder_adp"]
    result = smoke_load_regression_fixture(ROOT, entry)
    assert "cif.disorder.summary" in result.diagnostic_codes
    assert "cif.occupancy.summary" in result.diagnostic_codes
    assert "cif.adp.invalid" in result.diagnostic_codes
