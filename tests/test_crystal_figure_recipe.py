from __future__ import annotations

from copy import deepcopy
import json

import pytest

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.crystal.component_roles import apply_component_role_rules, assign_component_role, component_role_rows
from molecule_editor.crystal.figure_recipe import apply_figure_recipe, capture_figure_recipe, read_figure_recipe, run_recipe_batch, write_figure_recipe
from molecule_editor.crystal.figure_state import build_crystal_measurement, display_instance_ids


def _molecule(name="source"):
    symbols = ["C", "C", "O", "H", "H", "O", "H", "H"]
    positions = [(0, 0, 0), (1.5, 0, 0), (4, 0, 0), (4.9, 0, 0), (4, .9, 0),
                 (8, 0, 0), (8.9, 0, 0), (8, .9, 0)]
    return Molecule(name, "", [Atom(symbol, *point) for symbol, point in zip(symbols, positions)],
                    [Bond(0, 1), Bond(2, 3), Bond(2, 4), Bond(5, 6), Bond(5, 7)],
                    metadata={"crystal_view": True, "crystal_component_ids": [0, 0, 1, 1, 1, 2, 2, 2],
                              "crystal_instances": [dict(site_index=i, symop_index=0, cell_shift=[0, 0, 0],
                                                        label=f"{symbol}{i + 1}", occupancy=.5 if i == 2 else 1)
                                                    for i, symbol in enumerate(symbols)]})


def test_component_role_scopes_and_occupancy_keep_source_data():
    molecule = _molecule()
    atoms, bonds = deepcopy(molecule.atoms), deepcopy(molecule.bonds)
    rows = component_role_rows(molecule)
    assert rows[1].chemical_signature == rows[2].chemical_signature
    assert rows[1].source_sites != rows[2].source_sites
    state = assign_component_role(molecule, {}, 1, role="water", scope="chemical_component", visible=False)
    visible, styles = apply_component_role_rules(molecule, state, set(range(8)))
    assert visible == {0, 1}
    state = assign_component_role(molecule, state, 2, role="guest", scope="displayed_molecule", visible=True, style="VDW")
    visible, styles = apply_component_role_rules(molecule, state, set(range(8)))
    assert visible == {0, 1, 5, 6, 7}
    assert styles[5]["style"] == "VDW"
    state = assign_component_role(molecule, {}, 1, role="solvent", scope="independent_molecule", label="Solvent A", style="Line")
    state["occupancy_filter"] = {"minimum": .75, "maximum": 1, "include_unknown": False}
    visible, styles = apply_component_role_rules(molecule, state, set(range(8)))
    assert visible == {0, 1, 3, 4, 5, 6, 7}
    assert styles[3]["style"] == "Line"
    assert styles[5] == {}
    assert molecule.atoms == atoms and molecule.bonds == bonds
    assert molecule.metadata["crystal_instances"][2]["occupancy"] == .5


def test_component_rows_index_bonds_once_and_invalidate_on_geometry_change():
    from molecule_editor.core.geometry_stats import mark_molecule_geometry_changed

    class CountingBonds(list):
        iterations = 0

        def __iter__(self):
            self.iterations += 1
            return super().__iter__()

    molecule = _molecule()
    molecule.bonds = CountingBonds(molecule.bonds)
    first = component_role_rows(molecule)
    assert molecule.bonds.iterations == 1
    assert component_role_rows(molecule) is first
    molecule.atoms[2].symbol = "N"
    mark_molecule_geometry_changed(molecule)
    changed = component_role_rows(molecule)
    assert changed is not first
    assert changed[1].chemical_signature != changed[2].chemical_signature
    assert molecule.bonds.iterations == 2


def test_recipe_maps_reordered_target_images_and_recalculates_measurement(tmp_path):
    source = _molecule()
    ids = display_instance_ids(source)
    source.metadata["crystal_figure_state"] = {"styles": {ids[0]: "Ellipsoid"}, "hidden_instances": [ids[7]],
                                             "measurements": [build_crystal_measurement(source, [0, 1])]}
    recipe = capture_figure_recipe(source, camera={"parallel_scale": 4}, export={"dpi": 600})
    path = tmp_path / "figure.molevia-recipe"
    write_figure_recipe(path, recipe)
    assert read_figure_recipe(path) == recipe
    target = _molecule("target")
    records = target.metadata["crystal_instances"]
    # Source site indices can change between CIFs without changing the labels.
    for record in records:
        record["site_index"] += 100
    target.atoms[1].x = 2
    outcome = apply_figure_recipe(target, recipe)
    assert outcome.ok and all(item.status == "resolved" for item in outcome.references)
    target_ids = display_instance_ids(target)
    assert outcome.state["styles"] == {target_ids[0]: "Ellipsoid"}
    assert outcome.state["hidden_instances"] == [target_ids[7]]
    assert outcome.state["measurements"][0]["value"] == 2
    assert "crystal_figure_state" not in target.metadata
    assert outcome.camera == {"parallel_scale": 4}
    assert outcome.export == {"dpi": 600}


def test_recipe_missing_and_ambiguous_references_are_not_rebound():
    source = _molecule()
    ident = display_instance_ids(source)[2]
    source.metadata["crystal_figure_state"] = {"styles": {ident: "VDW"}}
    recipe = capture_figure_recipe(source)
    target = _molecule("target")
    target.metadata["crystal_instances"][2]["label"] = "different"
    outcome = apply_figure_recipe(target, recipe)
    assert not outcome.ok and outcome.state == {}
    assert outcome.references[0].status == "missing"
    target.metadata["crystal_instances"][2]["label"] = "O3"
    target.metadata["crystal_instances"][5]["label"] = "O3"
    outcome = apply_figure_recipe(target, recipe)
    assert not outcome.ok and outcome.references[0].status == "ambiguous"
    assert len(outcome.references[0].candidates) == 2
    target_ids = display_instance_ids(target)
    manual = apply_figure_recipe(target, recipe, explicit_mapping={ident: target_ids[5]})
    assert manual.ok and manual.references[0].status == "manual"
    assert manual.state["styles"] == {target_ids[5]: "VDW"}


def test_recipe_rejects_unresolved_source_and_future_version(tmp_path):
    source = _molecule()
    ident = json.dumps([None, None, 10000, 0, [0, 0, 0]], separators=(",", ":"))
    source.metadata["crystal_figure_state"] = {"hidden_instances": [ident]}
    recipe = capture_figure_recipe(source)
    assert apply_figure_recipe(source, recipe).references[0].status == "missing"
    recipe["schema_version"] = 2
    with pytest.raises(ValueError, match="schema version"):
        write_figure_recipe(tmp_path / "future.molevia-recipe", recipe)


def test_batch_retry_preserves_completed_output_and_records_failures(tmp_path):
    first, second = _molecule("first"), _molecule("second")
    recipe = capture_figure_recipe(first)
    calls = []
    failing = [True]

    def export(molecule, application, target):
        calls.append(molecule.name)
        if molecule.name == "second" and failing[0]:
            target.write_bytes(b"partial")
            raise OSError("simulated renderer failure")
        target.write_bytes(molecule.name.encode())

    initial = run_recipe_batch(recipe, [first, second], tmp_path, export)
    assert {row["status"] for row in initial["items"].values()} == {"success", "failed"}
    output = next(tmp_path.glob("figure-*.png"))
    previous_bytes, previous_mtime = output.read_bytes(), output.stat().st_mtime_ns
    assert not list(tmp_path.glob("*.pending.png"))
    failing[0] = False
    retried = run_recipe_batch(recipe, [first, second], tmp_path, export)
    assert calls == ["first", "second", "second"]
    assert all(row["status"] == "success" for row in retried["items"].values())
    assert output.read_bytes() == previous_bytes and output.stat().st_mtime_ns == previous_mtime
    output.write_bytes(b"user correction")
    conflict = run_recipe_batch(recipe, [first, second], tmp_path, export)
    assert "conflict" in {row["status"] for row in conflict["items"].values()}
    assert output.read_bytes() == b"user correction"


def test_batch_recovers_after_publishing_output_and_separates_distinct_recipes(tmp_path, monkeypatch):
    from molecule_editor.crystal import figure_recipe

    molecule = _molecule()
    recipe = capture_figure_recipe(molecule, export={"dpi": 300})
    writer = figure_recipe._write_scene_bytes

    def fail_final_manifest(path, payload):
        if any(item["status"] == "success" for item in json.loads(payload)["items"].values()):
            raise OSError("simulated interruption after publishing")
        writer(path, payload)

    def export(_source, application, target):
        target.write_bytes(str(application.export["dpi"]).encode())

    with monkeypatch.context() as patch:
        patch.setattr(figure_recipe, "_write_scene_bytes", fail_final_manifest)
        with pytest.raises(OSError, match="after publishing"):
            run_recipe_batch(recipe, [molecule], tmp_path, export)
    [original] = list(tmp_path.glob("figure-*.png"))

    def unexpected_export(*_):
        raise AssertionError("Already published output should be reused")

    resumed = run_recipe_batch(recipe, [molecule], tmp_path, unexpected_export)
    assert next(iter(resumed["items"].values()))["status"] == "success"
    second = capture_figure_recipe(molecule, export={"dpi": 600})
    run_recipe_batch(second, [molecule], tmp_path, export)
    assert {path.read_bytes() for path in tmp_path.glob("figure-*.png")} == {b"300", b"600"}
    assert original.read_bytes() == b"300"
