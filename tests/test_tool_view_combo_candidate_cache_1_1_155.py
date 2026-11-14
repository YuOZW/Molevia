from __future__ import annotations

from types import SimpleNamespace

import pytest

PySide6 = pytest.importorskip("PySide6")
from PySide6 import QtWidgets

from molecule_editor.gui.calculation_browser.tool_area_candidates import (
    cached_availability_probe,
    cached_combo_options,
    calculation_availability,
    populate_combo_from_options,
    reset_tool_view_availability_cache,
)


def _app() -> QtWidgets.QApplication:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app  # type: ignore[return-value]


class _Owner:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.events: list[tuple[str, dict]] = []

    def _tool_view_count(self, metric: str, amount: int = 1, **_metadata) -> None:  # noqa: ANN001
        self.counts[metric] = self.counts.get(metric, 0) + int(amount)

    def _tool_view_event(self, name: str, **metadata) -> None:  # noqa: ANN001
        self.events.append((name, metadata))


def test_tool_view_combo_options_are_cached_and_combo_population_is_signature_guarded() -> None:
    _app()
    owner = _Owner()
    labels = {"ball": "Ball", "stick": "Stick"}

    first = cached_combo_options(owner, object_name="visual_display_mode_combo", values=("ball", "stick"), labels=labels)
    second = cached_combo_options(owner, object_name="visual_display_mode_combo", values=("ball", "stick"), labels=labels)

    assert first is second
    assert owner.counts.get("combo_cache_miss") == 1
    assert owner.counts.get("combo_cache_hit") == 1

    combo = QtWidgets.QComboBox()
    populate_combo_from_options(combo, first, owner=owner, object_name="visual_display_mode_combo")
    assert combo.count() == 2
    populate_combo_from_options(combo, second, owner=owner, object_name="visual_display_mode_combo")
    assert combo.count() == 2
    assert owner.counts.get("combo_rebuild") == 1
    assert owner.counts.get("combo_populate_skipped") == 1


def test_availability_probe_cache_reuses_expensive_result_within_update() -> None:
    owner = _Owner()
    calls = {"count": 0}

    def factory() -> str:
        calls["count"] += 1
        return "available"

    assert cached_availability_probe(owner, ("probe", 1), factory, probe_name="probe") == "available"
    assert cached_availability_probe(owner, ("probe", 1), factory, probe_name="probe") == "available"
    assert calls["count"] == 1
    assert owner.counts.get("availability_cache_miss") == 1
    assert owner.counts.get("availability_cache_hit") == 1

    reset_tool_view_availability_cache(owner)
    assert cached_availability_probe(owner, ("probe", 1), factory, probe_name="probe") == "available"
    assert calls["count"] == 2


def test_calculation_availability_collects_repeated_tool_probes_once() -> None:
    class Owner(_Owner):
        def __init__(self) -> None:
            super().__init__()
            self.molecules = []
            self.property_calls = 0
            self.orbital_calls = 0
            self.freq_calls = 0
            self.td_calls = 0
            self.dipole_calls = 0

        def _property_tables_for_current_molecule(self, mol):  # noqa: ANN001
            self.property_calls += 1
            return ["table"]

        def _orbital_records_for_current_molecule(self, mol):  # noqa: ANN001
            self.orbital_calls += 1
            return ["orbital"]

        def _frequencies_for_current_job(self, mol):  # noqa: ANN001
            self.freq_calls += 1
            return ["freq"]

        def _td_states_for_current_job(self, mol):  # noqa: ANN001
            self.td_calls += 1
            return ["td"]

        def _current_dipole_vector(self, mol):  # noqa: ANN001
            self.dipole_calls += 1
            return (1.0, 0.0, 0.0)

    owner = Owner()
    mol = SimpleNamespace(metadata={"mulliken_charges": [0.1], "nmr_shieldings": [1]}, cube=object())

    first = calculation_availability(owner, mol, kind="gaussian_job")
    second = calculation_availability(owner, mol, kind="gaussian_job")

    assert first["has_property_tables"] is True
    assert second["has_orbital_records"] is True
    assert owner.property_calls == 1
    assert owner.orbital_calls == 1
    assert owner.freq_calls == 1
    assert owner.td_calls == 1
    assert owner.dipole_calls == 1
    assert owner.counts.get("availability_cache_hit") == 1
