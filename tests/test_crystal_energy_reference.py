"""Check external CE-HF energies and periodic geometry from the same CIF."""

import json
from pathlib import Path

import numpy as np
import pytest

from molecule_editor.crystal.energy_framework import read_energy_framework
from tests.test_crystal_hirshfeld_reference import reference_molecule


FIXTURES = Path(__file__).parent / "fixtures/crystal_r28"


def test_occ_energy_components_and_periodic_centroids_match_native_output():
    molecule = reference_molecule()
    record = read_energy_framework(FIXTURES / "acetic_ce_hf.energy.json", molecule)
    report = json.loads((FIXTURES / "reference.json").read_text(encoding="utf-8"))
    assert record["energy_unit"] == "kJ/mol"
    assert record["sign_convention"] == "negative_attractive"
    assert record["model"] == "CE-HF"
    assert len(record["pairs"]) == report["pair_count"] == 14
    for pair, native in zip(record["pairs"], report["pairs"], strict=True):
        assert pair["id"] == native["id"]
        assert pair["energies"] == native["energies"]
        for end in ("first", "second"):
            np.testing.assert_allclose(pair[end]["centroid"], native[end + "_centroid"], atol=1e-10, rtol=0)
    assert sum(pair["status"] == "resolved" for pair in record["pairs"]) == report["unique_pair_count"] == 7
    assert sum(pair["status"] == "duplicate" for pair in record["pairs"]) == 7
    assert not record["issues"]
    assert record["pairs"][0]["energies"]["total"] == pytest.approx(-43.26105348317411, abs=1e-12)
    assert record["pairs"][0]["energies"]["repulsion"] == pytest.approx(125.79047723374116, abs=1e-12)


def test_adapted_energies_preserve_native_pair_table_exactly():
    raw = json.loads((FIXTURES / "occ_ce_hf_pairs.json").read_text(encoding="utf-8"))
    adapted = json.loads((FIXTURES / "acetic_ce_hf.energy.json").read_text(encoding="utf-8"))
    names = {"Coulomb": "electrostatic", "Dispersion": "dispersion", "Exchange": "exchange",
             "Polarization": "polarization", "Repulsion": "repulsion", "Total": "total"}
    assert raw["model"] == "ce-hf"
    for pair, converted in zip(raw["pairs"][0], adapted["pairs"], strict=True):
        assert {names[key]: value for key, value in pair["energies"].items()} == converted["energies"]
