from __future__ import annotations

from pathlib import Path

import pytest

from molecule_editor.core.frame_topology import LazyFrameMolecule, SharedFrameTopology, atom_records
from molecule_editor.core.models import Atom, Bond, Molecule


def _water_frame(distance: float, *, symbols: tuple[str, str, str] = ("O", "H", "H")) -> str:
    coordinates = (
        (0.0, 0.0, 0.0),
        (distance, 0.0, 0.0),
        (-0.25, 0.92, 0.0),
    )
    lines = ["3", f"distance={distance}"]
    lines.extend(
        f"{symbol} {x:.6f} {y:.6f} {z:.6f}"
        for symbol, (x, y, z) in zip(symbols, coordinates)
    )
    return "\n".join(lines) + "\n"


def _hydrogen_pair_frame(distance: float) -> str:
    return f"2\ndistance={distance}\nH 0 0 0\nH {distance:.6f} 0 0\n"


def _count_inference_calls(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    import molecule_editor.core.bonds as bonds_module

    original = bonds_module.infer_bonds
    calls = [0]

    def counted(molecule):  # noqa: ANN001, ANN202
        calls[0] += 1
        return original(molecule)

    monkeypatch.setattr(bonds_module, "infer_bonds", counted)
    return calls


def test_compatibility_assessment_reports_precise_structural_reasons() -> None:
    anchor = Molecule(
        name="anchor",
        path="",
        atoms=[Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.96, 0.0, 0.0), Atom("H", -0.25, 0.92, 0.0)],
        bonds=[Bond(0, 1, 1), Bond(0, 2, 1)],
    )
    topology = SharedFrameTopology.from_molecule(anchor)

    count_change = topology.assess_compatibility(atom_records(anchor.atoms[:2]))
    assert count_change.compatible is False
    assert count_change.primary_reason == "atom_count_changed"
    assert count_change.requires_confirmation is False

    reordered = [Atom("H", 0.0, 0.0, 0.0), Atom("O", 0.96, 0.0, 0.0), Atom("H", -0.25, 0.92, 0.0)]
    order_change = topology.assess_compatibility(atom_records(reordered))
    assert order_change.primary_reason == "element_order_changed"
    assert order_change.requires_confirmation is False

    stretched = [Atom("O", 0.0, 0.0, 0.0), Atom("H", 3.5, 0.0, 0.0), Atom("H", -0.25, 0.92, 0.0)]
    broken = topology.assess_compatibility(atom_records(stretched))
    assert broken.compatible is False
    assert "bond_break_detected" in broken.reasons
    assert broken.requires_confirmation is True
    assert broken.signatures

    moderately_stretched = [Atom("O", 0.0, 0.0, 0.0), Atom("H", 2.05, 0.0, 0.0), Atom("H", -0.25, 0.92, 0.0)]
    ratio_excursion = topology.assess_compatibility(atom_records(moderately_stretched))
    assert ratio_excursion.primary_reason == "distance_ratio_exceeded"
    assert broken.confirms(ratio_excursion) is True


def test_transient_distance_excursion_keeps_xyz_topology_shared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "transient_stretch.xyz"
    path.write_text(_water_frame(0.96) + _water_frame(2.05) + _water_frame(0.98), encoding="utf-8")
    calls = _count_inference_calls(monkeypatch)

    from molecule_editor.core.molecule_io import read_xyz_all

    molecules = read_xyz_all(str(path))

    assert calls[0] == 1
    assert all(molecule.metadata["shared_topology_segment"] == 1 for molecule in molecules)
    assert isinstance(molecules[1], LazyFrameMolecule)
    assert molecules[1].metadata["topology_hysteresis_action"] == "transient_shared"
    assert "distance_ratio_exceeded" in molecules[1].metadata["topology_compatibility_reasons"]


def test_persistent_bond_break_retroactively_starts_segment_at_first_changed_frame(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "confirmed_break.xyz"
    path.write_text(_water_frame(0.96) + _water_frame(3.50) + _water_frame(3.60), encoding="utf-8")
    calls = _count_inference_calls(monkeypatch)

    from molecule_editor.core.molecule_io import read_xyz_all

    molecules = read_xyz_all(str(path))

    assert calls[0] == 2
    assert not isinstance(molecules[1], LazyFrameMolecule)
    assert molecules[1].metadata["topology_fallback_reason"] == "bond_break_detected"
    assert molecules[1].metadata["topology_hysteresis_action"] == "confirmed"
    assert "topology_hash_mismatch" in molecules[1].metadata["topology_fallback_reasons"]
    assert isinstance(molecules[2], LazyFrameMolecule)
    assert molecules[2].metadata["shared_topology_segment"] == 2


def test_transient_nonbonded_contact_does_not_create_a_new_segment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "transient_formation.xyz"
    path.write_text(
        _hydrogen_pair_frame(3.0) + _hydrogen_pair_frame(0.74) + _hydrogen_pair_frame(3.1),
        encoding="utf-8",
    )
    calls = _count_inference_calls(monkeypatch)

    from molecule_editor.core.molecule_io import read_xyz_all

    molecules = read_xyz_all(str(path))

    assert calls[0] == 1
    assert isinstance(molecules[1], LazyFrameMolecule)
    assert molecules[1].metadata["topology_hysteresis_action"] == "transient_shared"
    assert molecules[1].metadata["topology_compatibility_reasons"] == ["bond_formation_detected"]
    assert isinstance(molecules[2], LazyFrameMolecule)


def test_persistent_bond_formation_starts_segment_at_first_formed_frame(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "confirmed_formation.xyz"
    path.write_text(
        _hydrogen_pair_frame(3.0) + _hydrogen_pair_frame(0.74) + _hydrogen_pair_frame(0.76),
        encoding="utf-8",
    )
    calls = _count_inference_calls(monkeypatch)

    from molecule_editor.core.molecule_io import read_xyz_all

    molecules = read_xyz_all(str(path))

    assert calls[0] == 2
    assert not isinstance(molecules[1], LazyFrameMolecule)
    assert molecules[1].metadata["topology_fallback_reason"] == "bond_formation_detected"
    assert molecules[1].metadata["topology_hysteresis_action"] == "confirmed"
    assert len(molecules[1].bonds) == 1
    assert isinstance(molecules[2], LazyFrameMolecule)
    assert molecules[2].metadata["shared_topology_segment"] == 2


def test_element_order_change_falls_back_immediately_with_reason(tmp_path: Path) -> None:
    path = tmp_path / "reordered.xyz"
    path.write_text(
        _water_frame(0.96) + _water_frame(0.96, symbols=("H", "O", "H")),
        encoding="utf-8",
    )

    from molecule_editor.core.molecule_io import read_xyz_all

    molecules = read_xyz_all(str(path))

    assert not isinstance(molecules[1], LazyFrameMolecule)
    assert molecules[1].metadata["topology_fallback_reason"] == "element_order_changed"
    assert molecules[1].metadata["topology_hysteresis_action"] == "immediate"


def test_optimization_like_trajectory_avoids_unnecessary_fallbacks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "optimization.xyz"
    distances = [0.96 + 0.12 * ((index % 7) - 3) / 3.0 for index in range(38)]
    path.write_text("".join(_water_frame(distance) for distance in distances), encoding="utf-8")
    calls = _count_inference_calls(monkeypatch)

    from molecule_editor.core.molecule_io import read_xyz_all

    molecules = read_xyz_all(str(path))

    anchors = [molecule for molecule in molecules if not isinstance(molecule, LazyFrameMolecule)]
    assert calls[0] <= 3
    assert len(anchors) <= 3
    assert max(molecule.metadata["shared_topology_segment"] for molecule in molecules) <= 3


def test_startup_suite_extracts_and_aggregates_fallback_reason_counts() -> None:
    from tools.profile_startup_suite import aggregate_case, extract_run_metrics

    raw = {
        "available": True,
        "child_return_code": 0,
        "startup_trace": {
            "events": [
                {"kind": "span", "name": "frame_topology.fallback", "metadata": {"reasons": ["bond_break_detected", "topology_hash_mismatch"]}},
                {"kind": "span", "name": "frame_topology.fallback", "metadata": {"reason": "element_order_changed"}},
            ],
            "span_summary": {},
        },
    }
    metrics = extract_run_metrics(raw)
    assert metrics["frame_topology_fallback_reason_counts"] == {
        "bond_break_detected": 1,
        "element_order_changed": 1,
        "topology_hash_mismatch": 1,
    }

    aggregate = aggregate_case(
        {"id": "xyz", "label": "XYZ", "category": "xyz", "scenario": "startup_open", "paths": ["a.xyz"]},
        [
            {"run_index": 1, "metrics": metrics},
            {"run_index": 2, "metrics": metrics},
        ],
    )
    assert aggregate["frame_topology_fallback_reason_counts"] == {
        "bond_break_detected": 1,
        "element_order_changed": 1,
        "topology_hash_mismatch": 1,
    }
    assert aggregate["frame_topology_fallback_reason_counts_total"] == {
        "bond_break_detected": 2,
        "element_order_changed": 2,
        "topology_hash_mismatch": 2,
    }
