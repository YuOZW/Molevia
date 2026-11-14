from molecule_editor.crystal.disorder import DisorderSelectionOptions, select_records, summarize_disorder


def test_disorder_summary_and_major_selection():
    records = [
        {"label": "C1A", "occupancy": 0.60, "disorder_assembly": "A", "disorder_group": "1"},
        {"label": "C1B", "occupancy": 0.40, "disorder_assembly": "A", "disorder_group": "2"},
        {"label": "O1", "occupancy": 1.00},
    ]
    summary = summarize_disorder(records)
    assert summary["partial_occupancy_sites"] == 2
    assert summary["disordered_sites"] == 2
    assert summary["assemblies"] == {"A": 2}

    keep = select_records(records, DisorderSelectionOptions(major_occupancy_only=True))
    assert keep == [0, 2]

    keep_group = select_records(records, DisorderSelectionOptions(disorder_group="2"))
    assert keep_group == [1]


def test_disorder_filters_can_include_unset_group_and_multiple_assemblies():
    records = [
        {"label": "C1A", "occupancy": 0.60, "disorder_assembly": "A", "disorder_group": "1"},
        {"label": "C1B", "occupancy": 0.40, "disorder_assembly": "B", "disorder_group": "2"},
        {"label": "O1", "occupancy": 1.00},
        {"label": "N1", "occupancy": 1.00, "disorder_assembly": "B"},
    ]

    keep = select_records(records, DisorderSelectionOptions(disorder_groups=["2"], include_ungrouped=True))
    assert keep == [1, 2, 3]

    keep = select_records(records, DisorderSelectionOptions(disorder_assemblies=["A", "B"], include_unassembled=False))
    assert keep == [0, 1, 3]

    keep = select_records(records, DisorderSelectionOptions(disorder_assemblies=["B"], include_unassembled=True))
    assert keep == [1, 2, 3]
