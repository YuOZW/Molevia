from molecule_editor.crystal.disorder import DisorderSelectionOptions, resolve_assembly_choices, select_records, summarize_disorder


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


def test_major_group_keeps_common_sites_and_preserves_independent_assemblies():
    records = [
        {"label": "common", "occupancy": 1.0, "disorder_assembly": "A"},
        {"label": "A1", "occupancy": 0.6, "disorder_assembly": "A", "disorder_group": "1"},
        {"label": "A2", "occupancy": 0.6, "disorder_assembly": "A", "disorder_group": "1"},
        {"label": "A3", "occupancy": 0.4, "disorder_assembly": "A", "disorder_group": "2"},
        {"label": "B1", "occupancy": 0.3, "disorder_assembly": "B", "disorder_group": "1"},
        {"label": "B2", "occupancy": 0.7, "disorder_assembly": "B", "disorder_group": "2"},
    ]
    options = DisorderSelectionOptions(major_occupancy_only=True)
    assert select_records(records, options) == [0, 1, 2, 5]
    assert resolve_assembly_choices(records, options) == ({"A": "1", "B": "2"}, {})
    assert select_records(records, DisorderSelectionOptions(assembly_choices={"A": "2", "B": "1"})) == [0, 3, 4]


def test_uncertain_assemblies_keep_whole_groups_for_explicit_resolution():
    records = [
        {"occupancy": 0.5, "disorder_assembly": "tie", "disorder_group": "1"},
        {"occupancy": 0.5, "disorder_assembly": "tie", "disorder_group": "2"},
        {"occupancy": 0.6, "disorder_assembly": "mixed", "disorder_group": "1"},
        {"occupancy": 0.4, "disorder_assembly": "mixed", "disorder_group": "1"},
        {"occupancy": 0.3, "disorder_assembly": "mixed", "disorder_group": "2"},
        {"disorder_assembly": "missing", "disorder_group": "1"},
        {"occupancy": 0.4, "disorder_assembly": "missing", "disorder_group": "2"},
        {"occupancy": 0.6, "disorder_group": "1"},
        {"occupancy": 0.4, "disorder_group": "2"},
    ]
    options = DisorderSelectionOptions(major_occupancy_only=True)
    assert select_records(records, options) == list(range(len(records)))
    chosen, unresolved = resolve_assembly_choices(records, options)
    assert chosen == {}
    assert set(unresolved) == {"tie", "mixed", "missing", ""}
    explicit = DisorderSelectionOptions(major_occupancy_only=True, assembly_choices={"mixed": "1", "tie": "2"})
    assert select_records(records, explicit) == [1, 2, 3, 5, 6, 7, 8]


def test_generated_images_share_only_the_chosen_periodic_display_model():
    from molecule_editor.crystal.disorder_adp_ui import build_disorder_visibility_plan

    records = [
        {"occupancy": 0.6, "disorder_assembly": "A", "disorder_group": "1", "cell_shift": shift}
        for shift in [(0, 0, 0), (1, 0, 0)]
    ] + [
        {"occupancy": 0.4, "disorder_assembly": "A", "disorder_group": "2", "cell_shift": shift}
        for shift in [(0, 0, 0), (1, 0, 0)]
    ]
    plan = build_disorder_visibility_plan(records, {"crystal.disorder_assembly_choices": {"A": "2"}})
    assert plan.keep_indices == (2, 3)
    assert plan.assembly_choices == (("A", "2"),)
    missing = build_disorder_visibility_plan(records, {"crystal.disorder_assembly_choices": {"A": "99"}})
    assert missing.keep_indices == (0, 1, 2, 3)
    assert dict(missing.unresolved_assemblies)["A"]
