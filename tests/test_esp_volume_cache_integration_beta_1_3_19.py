from __future__ import annotations

import numpy as np

from molecule_editor.core.models import Atom, CubeData, Molecule
from molecule_editor.core.surface_map_workflow import SurfaceMapWorkflow
from molecule_editor.core.volume_cache import VolumeCache
from molecule_editor.core.volumetric import VolumeGrid


def _external_esp_cube() -> CubeData:
    grid = VolumeGrid(
        (2, 2, 2),
        (0.0, 0.0, 0.0),
        ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        np.linspace(-0.4, 0.4, 8, dtype=np.float32),
    )
    return CubeData("external_esp.cube", None, grid.scalar_range, kind="esp", label="program ESP", grid=grid)


def test_point_charge_esp_generation_registers_volume_cache_provenance() -> None:
    mol = Molecule(
        "hcl",
        "hcl.log",
        [Atom("H", -0.5, 0.0, 0.0, charge=0.4), Atom("Cl", 0.5, 0.0, 0.0, charge=-0.4)],
    )
    cache = VolumeCache()
    workflow = SurfaceMapWorkflow(cache)

    prepared = workflow.prepare_esp_volume(mol, quality="Low", charge_source="auto")
    assert prepared.cube.kind == "esp"
    assert prepared.charge_source == "atom_charge"
    assert prepared.cube.render_options["esp_source"] == "point_charge_estimate"
    assert prepared.cube.render_options["quantitative"] is False
    assert prepared.quality == "Low"

    entry = workflow.register_esp_volume(prepared)
    assert entry in cache.entries(kind="esp")
    assert "surface_map" in entry.tags
    assert "point_charge_esp" in entry.tags
    assert "定量ESPには外部プログラム生成Cubeを優先" in entry.note


def test_external_esp_cube_is_preferred_over_point_charge_estimate() -> None:
    mol = Molecule("h", "h.log", [Atom("H", 0.0, 0.0, 0.0, charge=1.0)])
    cache = VolumeCache()
    workflow = SurfaceMapWorkflow(cache)
    external = cache.put_cube(
        _external_esp_cube(), source_id="external", kind="esp", label="program ESP", note="external program ESP", tags=("external", "quantitative")
    )
    generated = workflow.register_esp_volume(workflow.prepare_esp_volume(mol, quality="Low"))

    preferred = workflow.preferred_esp_entries()
    assert preferred[0] is external
    assert preferred[-1] is generated


def test_mulliken_and_npa_charge_sources_are_exposed_when_available() -> None:
    mol = Molecule(
        "co",
        "co.log",
        [Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.1, 0.0, 0.0)],
        metadata={"charge_populations": {"Mulliken": [0.2, -0.2], "NPA": [0.35, -0.35]}},
    )
    workflow = SurfaceMapWorkflow(VolumeCache())
    sources = workflow.available_charge_sources(mol)
    assert "mulliken" in sources
    assert "npa" in sources
    mulliken = workflow.prepare_esp_volume(mol, quality="Low", charge_source="mulliken")
    npa = workflow.prepare_esp_volume(mol, quality="Low", charge_source="npa")
    assert mulliken.charge_source == "mulliken"
    assert npa.charge_source == "npa"
    assert not np.allclose(mulliken.cube.grid.values, npa.cube.grid.values)


def test_surface_manager_keeps_explicit_empty_volume_cache_instance() -> None:
    from molecule_editor.core.surface_manager import SurfaceManager

    cache = VolumeCache()
    manager = SurfaceManager(cache=cache)
    workflow = SurfaceMapWorkflow(cache)
    assert manager.cache is cache
    assert workflow.cache is cache
