from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from molecule_editor.core.models import Atom, Molecule


def _sample_molecule() -> Molecule:
    return Molecule(
        "crystal-display",
        "",
        [
            Atom("O", 0.0, 0.0, 0.0),
            Atom("H", 0.0, 0.0, 1.0),
            Atom("O", 0.0, 0.0, 2.65),
            Atom("Cl", 3.0, 0.0, 0.0),
            Atom("C", 4.5, 0.0, 0.0),
            Atom("C", 1.5, 1.5, 0.0),
        ],
        read_only=True,
        metadata={"document_kind": "cif", "crystal_structure": object()},
    )


def _sample_interactions() -> list[dict]:
    return [
        {
            "type": "hbond",
            "label": "O1-H2···O3",
            "atoms": (0, 1, 2),
            "line": (1, 2),
            "distance": 1.65,
            "angle": 171.2,
            "symmetry_code": "1+x,y,z",
            "intermolecular": True,
        },
        {
            "type": "short_contact",
            "label": "O1···Cl4",
            "atoms": (0, 3),
            "line": (0, 3),
            "distance": 2.85,
            "criteria": {"symmetry_code": "-x,1-y,z"},
        },
        {
            "type": "halogen_bond",
            "label": "C5-Cl4···O3",
            "atoms": (4, 3, 2),
            "line": (3, 2),
            "distance": 3.05,
            "angle": 164.0,
        },
        {
            "type": "pi_pi",
            "label": "π–π ring A···ring B",
            "rings": ((0, 1, 5, 4, 3, 2), (0, 2, 3, 4, 5, 1)),
            "points": ((0.0, 0.0, 0.0), (0.0, 0.0, 3.4)),
            "distance": 3.4,
        },
        {
            "type": "ch_pi",
            "label": "C-H···π",
            "atoms": (4, 5),
            "ring": (0, 1, 2, 3, 4, 5),
            "points": ((4.5, 0.0, 0.0), (1.0, 1.0, 0.0)),
            "distance": 2.7,
            "angle": 145.0,
        },
        {
            "type": "custom_contact",
            "label": "User contact",
            "atoms": (2, 5),
            "line": (2, 5),
            "distance": 3.2,
            "symmetry": ["x,1+y,z"],
        },
    ]


def test_1_1_88_contact_table_rows_cover_major_interaction_types_and_symmetry_codes() -> None:
    from molecule_editor.crystal.interaction_explorer import build_crystal_contact_table_rows

    rows = build_crystal_contact_table_rows(_sample_molecule(), _sample_interactions())

    assert [row.kind for row in rows] == [
        "hbond",
        "short_contact",
        "halogen_bond",
        "pi_pi",
        "ch_pi",
        "custom_contact",
    ]
    assert rows[0].display_type == "H-bond"
    assert rows[0].atom_text == "O1;H2;O3"
    assert rows[0].line == (1, 2)
    assert rows[0].symmetry_code == "1+x,y,z"
    assert rows[1].symmetry_code == "-x,1-y,z"
    assert rows[3].atom_indices == (0, 1, 5, 4, 3, 2)
    assert rows[4].atom_indices == (4, 5, 0, 1, 2, 3)
    assert "171.2" in rows[0].measurement_label
    assert "1.65" in rows[0].measurement_label
    assert "sym=" in rows[0].measurement_label


def test_1_1_88_contact_row_click_builds_3d_highlight_plan_with_labels_and_legend() -> None:
    from molecule_editor.crystal.interaction_explorer import (
        build_crystal_contact_table_rows,
        contact_rows_to_highlight_plan,
    )

    mol = _sample_molecule()
    rows = build_crystal_contact_table_rows(mol, _sample_interactions())
    plan = contact_rows_to_highlight_plan(mol, rows, [0, 2])

    assert plan.selected_atom_indices == (0, 1, 2, 4, 3)
    assert len(plan.records) == 2
    assert plan.records[0].line == (1, 2)
    assert any("H-bond" in label.text and "1.65" in label.text for label in plan.labels)
    assert {legend.kind for legend in plan.legend} == {"hbond", "halogen_bond"}
    overlay = plan.overlay_interactions()
    assert overlay[0]["type"] == "selected"
    assert overlay[0]["original_type"] == "hbond"


def test_1_1_88_contact_table_csv_includes_distance_angle_atoms_and_symmetry() -> None:
    from molecule_editor.crystal.interaction_explorer import build_crystal_contact_table_rows, contact_table_rows_to_csv

    rows = build_crystal_contact_table_rows(_sample_molecule(), _sample_interactions()[:2])
    csv = contact_table_rows_to_csv(rows)

    assert "index,type,display_type,label,distance,angle,intermolecular,atoms,elements,symmetry_code" in csv
    assert "O1;H2;O3" in csv
    assert "1+x,y,z" in csv
    assert "-x,1-y,z" in csv


def test_1_1_88_dock_model_uses_contact_table_rows_for_filter_csv_and_highlight() -> None:
    from molecule_editor.crystal.contact_filters import ContactFilterOptions
    from molecule_editor.gui.crystal_interaction_dock import CrystalInteractionDockModel

    model = CrystalInteractionDockModel()
    model.set_data(_sample_molecule(), _sample_interactions())
    model.apply_filter(ContactFilterOptions.from_strings(types="hbond,custom_contact"))

    assert [row.kind for row in model.table_rows] == ["hbond", "custom_contact"]
    assert model.table_rows[0].symmetry_code == "1+x,y,z"
    assert "custom_contact" in model.csv()
    plan = model.highlight_plan([1])
    assert plan.selected_atom_indices == (2, 5)
    assert "Custom" in plan.summary_text() or "custom" in plan.summary_text().lower()
