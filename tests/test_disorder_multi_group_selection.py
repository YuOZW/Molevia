from __future__ import annotations

from molecule_editor.crystal.disorder import DisorderSelectionOptions, select_records


def test_disorder_selection_accepts_multiple_group_candidates() -> None:
    records = [
        {"label": "A", "occupancy": 0.5, "disorder_group": "1"},
        {"label": "B", "occupancy": 0.5, "disorder_group": "2"},
        {"label": "C", "occupancy": 0.5, "disorder_group": "3"},
        {"label": "D", "occupancy": 1.0, "disorder_group": ""},
    ]

    keep = select_records(records, DisorderSelectionOptions(disorder_groups=("1", "3")))

    assert keep == [0, 2]


def test_disorder_selection_keeps_legacy_comma_separated_group_filter() -> None:
    records = [
        {"label": "A", "disorder_group": "1"},
        {"label": "B", "disorder_group": "2"},
        {"label": "C", "disorder_group": "3"},
    ]

    keep = select_records(records, DisorderSelectionOptions(disorder_group="1,2"))

    assert keep == [0, 1]
