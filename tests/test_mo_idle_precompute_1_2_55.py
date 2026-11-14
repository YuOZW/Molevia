from __future__ import annotations

from molecule_editor.core.mo_idle_precompute import plan_idle_mo_precompute


def _restricted_orbitals() -> list[dict]:
    records = []
    for index in range(1, 7):
        if index == 3:
            rank = "HOMO"
            occ = 2.0
        elif index < 3:
            rank = f"HOMO-{3-index}"
            occ = 2.0
        elif index == 4:
            rank = "LUMO"
            occ = 0.0
        else:
            rank = f"LUMO+{index-4}"
            occ = 0.0
        records.append(
            {
                "index": index,
                "rank": rank,
                "spin": "Restricted",
                "spin_label": "制限",
                "occupation": occ,
                "coefficient_field": "Alpha MO coefficients",
                "coeff_offset": (index - 1) * 12,
                "coeff_length": 12,
                "is_placeholder_drawable": True,
            }
        )
    return records


def test_idle_precompute_prioritizes_neighbours_around_current_homo() -> None:
    orbitals = _restricted_orbitals()
    current = dict(orbitals[2])
    current.update(spin="Alpha", spin_label="α", occupation=1.0)

    planned = plan_idle_mo_precompute(current, orbitals, limit=4)

    assert [int(item["index"]) for item in planned] == [2, 4, 1, 5]
    assert all(item["spin"] == "Alpha" for item in planned)
    assert all(item["spin_label"] == "α" for item in planned)


def test_idle_precompute_prioritizes_neighbours_around_current_lumo() -> None:
    orbitals = _restricted_orbitals()
    current = dict(orbitals[3])
    current.update(spin="Beta", spin_label="β", occupation=0.0)

    planned = plan_idle_mo_precompute(current, orbitals, limit=4)

    assert [int(item["index"]) for item in planned] == [3, 5, 2, 6]
    assert all(item["spin"] == "Beta" for item in planned)


def test_idle_precompute_filters_other_spin_and_undrawable_records() -> None:
    orbitals = [
        {"index": 4, "rank": "α-HOMO", "spin": "Alpha", "spin_label": "α", "coefficient_field": "Alpha MO coefficients", "is_placeholder_drawable": True},
        {"index": 3, "rank": "α-HOMO-1", "spin": "Alpha", "spin_label": "α", "coefficient_field": "Alpha MO coefficients", "is_placeholder_drawable": False},
        {"index": 5, "rank": "α-LUMO", "spin": "Alpha", "spin_label": "α", "coefficient_field": "Alpha MO coefficients", "is_placeholder_drawable": True},
        {"index": 4, "rank": "β-HOMO", "spin": "Beta", "spin_label": "β", "coefficient_field": "Beta MO coefficients", "is_placeholder_drawable": True},
    ]

    planned = plan_idle_mo_precompute(orbitals[0], orbitals, limit=4)

    assert [int(item["index"]) for item in planned] == [5]
    assert planned[0]["spin"] == "Alpha"


def test_idle_precompute_never_requeues_current_or_duplicates() -> None:
    orbitals = _restricted_orbitals()
    orbitals.append(dict(orbitals[3]))
    current = dict(orbitals[2])
    current.update(spin="Alpha", spin_label="α")

    planned = plan_idle_mo_precompute(current, orbitals, limit=10)
    indexes = [int(item["index"]) for item in planned]

    assert 3 not in indexes
    assert indexes.count(4) == 1
