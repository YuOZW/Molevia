import pytest

pytestmark = pytest.mark.performance

from molecule_editor.crystal.contact_filters import ContactFilterOptions, filter_interactions, summarize_filtered_interactions


def test_contact_filter_performance_smoke() -> None:
    records = [
        {"type": "hbond" if i % 2 == 0 else "short_contact", "distance": 1.5 + (i % 20) * 0.05, "label": f"contact-{i}"}
        for i in range(1000)
    ]
    filtered = filter_interactions(records, ContactFilterOptions(types={"hbond"}, max_distance=2.0))
    summary = summarize_filtered_interactions(filtered)
    assert summary["count"] > 0
    assert set(summary["counts_by_type"]) == {"hbond"}
