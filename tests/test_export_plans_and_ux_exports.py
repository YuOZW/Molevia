from __future__ import annotations

import csv
import io
from pathlib import Path

from molecule_editor.core.export_plans import (
    AnimationExportPlan,
    RotationFramePlan,
    default_image_templates,
)
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.ux_exports import (
    atoms_csv_text,
    bonds_csv_text,
    crystal_interactions_csv_text,
    molecule_report_text,
    overlay_rmsd_csv_text,
    selected_measurements_csv_text,
    shortcuts_text,
    user_manual_text,
)


def _rows(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text)))


def _water() -> Molecule:
    return Molecule(
        name="water",
        path="water.xyz",
        atoms=[
            Atom("O", 0.0, 0.0, 0.0, -0.2),
            Atom("H", 0.0, 0.0, 1.0, 0.1),
            Atom("H", 1.0, 0.0, 0.0, 0.1),
        ],
        bonds=[Bond(0, 1, 1), Bond(0, 2, 1), Bond(1, 99, 1)],
    )


def test_rotation_frame_plan_clamps_frame_count_and_generates_manifest(tmp_path: Path) -> None:
    plan = RotationFramePlan(tmp_path, prefix="spin", frames=0, scale=2, transparent=True, degrees=180.0)

    assert plan.frame_paths() == [tmp_path / "spin_0001.png"]
    assert plan.azimuths() == [0.0]
    assert plan.to_manifest() == {
        "directory": str(tmp_path),
        "prefix": "spin",
        "frames": 0,
        "scale": 2,
        "transparent": True,
        "degrees": 180.0,
        "paths": [str(tmp_path / "spin_0001.png")],
    }


def test_rotation_frame_plan_uses_stable_numbered_paths_and_even_azimuths(tmp_path: Path) -> None:
    plan = RotationFramePlan(tmp_path, prefix="", frames=4, degrees=360.0)

    assert [path.name for path in plan.frame_paths()] == [
        "frame_0001.png",
        "frame_0002.png",
        "frame_0003.png",
        "frame_0004.png",
    ]
    assert plan.azimuths() == [0.0, 90.0, 180.0, 270.0]


def test_default_image_templates_and_animation_writer_policy() -> None:
    templates = default_image_templates()

    assert set(templates) == {"screen", "publication_png", "poster"}
    assert templates["publication_png"].to_dict()["transparent"] is True
    assert AnimationExportPlan("rotation", 12, optional_writer="imageio").is_video_writer_required() is True
    assert AnimationExportPlan("rotation", 12, optional_writer="frames").is_video_writer_required() is False


def test_atoms_and_bonds_csv_export_formats_coordinates_charges_and_lengths() -> None:
    mol = _water()

    atom_rows = _rows(atoms_csv_text(mol))
    assert atom_rows[0] == ["index", "element", "x_A", "y_A", "z_A", "charge"]
    assert atom_rows[1] == ["1", "O", "0", "0", "0", "-0.2"]
    assert atom_rows[3] == ["3", "H", "1", "0", "0", "0.1"]

    bond_rows = _rows(bonds_csv_text(mol))
    assert bond_rows[0] == ["index", "atom_i", "atom_j", "order", "length_A"]
    assert bond_rows[1] == ["1", "1", "2", "1", "1"]
    assert bond_rows[2] == ["2", "1", "3", "1", "1"]
    assert bond_rows[3] == ["3", "2", "100", "1", ""]


def test_selected_measurements_csv_selects_distance_angle_dihedral_and_counts() -> None:
    mol = Molecule(
        name="chain",
        path="",
        atoms=[Atom("C", 0, 0, 0), Atom("C", 1, 0, 0), Atom("C", 1, 1, 0), Atom("C", 1, 1, 1)],
    )

    assert _rows(selected_measurements_csv_text(mol, [0, 1]))[1] == ["selected", "1 2", "distance", "1", "A"]
    assert _rows(selected_measurements_csv_text(mol, [0, 1, 2]))[1][2:] == ["angle", "90", "deg"]
    assert _rows(selected_measurements_csv_text(mol, [0, 1, 2, 3]))[1][2:] == ["dihedral", "-90", "deg"]
    assert _rows(selected_measurements_csv_text(mol, [0, 99, -1]))[1] == ["selected", "1", "atom_count", "1", ""]


def test_report_and_table_exports_cover_crystal_overlay_and_help_texts() -> None:
    mol = _water()
    mol.metadata["calculation_overview"] = {"method": "B3LYP", "charge": 0}
    report = molecule_report_text(mol)
    assert report.startswith("Molevia report\nGenerated: ")
    assert "Calculation overview" in report
    assert "method: B3LYP" in report

    interactions = [
        {"type": "hbond", "donor": 0, "hydrogen": 1, "acceptor": 2, "distance_A": 1.87654321, "angle_deg": 179.9, "label": "O-H...O"},
        {"type": "contact", "atom_i": "A1", "atom_j": None, "d": "bad", "description": "manual"},
    ]
    rows = _rows(crystal_interactions_csv_text(interactions))
    assert rows[1] == ["1", "hbond", "1", "3", "2", "1.8765432", "179.9", "O-H...O"]
    assert rows[2] == ["2", "contact", "A1", "", "", "bad", "", "manual"]

    overlay = Molecule(
        name="overlay",
        path="",
        atoms=[],
        metadata={"overlay_pair_results": [{"reference": "ref", "mobile": "mob", "rmsd_A": 0.123456789, "n_atoms": 7}]},
    )
    assert _rows(overlay_rmsd_csv_text(overlay))[1] == ["1", "ref", "mob", "0.12345679", "7"]
    assert "分子編集" in user_manual_text()
    assert "Ctrl+O" in shortcuts_text()
