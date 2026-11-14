from pathlib import Path


def test_gaussian_strict_no_resolve_context_defers_list_dict_text(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core.gaussian_lazy import GaussianLazyDict, GaussianLazyList, GaussianLazyText, gaussian_no_resolve_context

    calls: list[str] = []
    lazy_list = GaussianLazyList("job.log", 0, 10, "frequencies", resolver=lambda *args: calls.append("list") or [1])
    lazy_dict = GaussianLazyDict("job.log", 0, 10, "orbital_analysis", extra={"source": "Gaussian log"}, resolver=lambda *args: calls.append("dict") or {"orbitals": [1]})
    lazy_text = GaussianLazyText("job.log", 0, 10, "scf_history", resolver=lambda *args: calls.append("text") or "SCF")

    with gaussian_no_resolve_context("side_summary"):
        assert list(lazy_list) == []
        assert len(lazy_list) == 0
        assert lazy_dict.get("source") == "Gaussian log"
        assert list(lazy_dict.keys()) == ["source"]
        assert str(lazy_text) == ""

    assert calls == []
    assert not lazy_list.is_resolved
    assert not lazy_dict.is_resolved
    assert not lazy_text.is_resolved


def test_property_tables_do_not_materialize_lazy_orbitals() -> None:
    from molecule_editor.core.gaussian_lazy import GaussianLazyDict
    from molecule_editor.core.models import Atom, Molecule
    from molecule_editor.core.property_tables import orbital_energy_table_from_molecule

    calls: list[str] = []
    mol = Molecule("H", "", atoms=[Atom("H", 0.0, 0.0, 0.0)], metadata={
        "orbital_analysis": GaussianLazyDict(
            "job.log",
            0,
            10,
            "orbital_analysis",
            extra={"source": "Gaussian log"},
            resolver=lambda *args: calls.append("dict") or {"orbitals": [{"index": 1, "energy_ev": -1.0, "occupation": 2.0}]},
        )
    })

    table = orbital_energy_table_from_molecule(mol)
    assert table.rows == ()
    assert calls == []
    assert not mol.metadata["orbital_analysis"].is_resolved


def test_explicit_gaussian_detail_resolve_materializes_payload(monkeypatch, tmp_path: Path) -> None:
    from molecule_editor.core.gaussian_lazy import clear_gaussian_lazy_cache_for_tests
    clear_gaussian_lazy_cache_for_tests()
    monkeypatch.setenv("MOLEVIA_UX_TRACE", "1")
    monkeypatch.setenv("MOLEVIA_PERF_TRACE_DIR", str(tmp_path))
    from molecule_editor.core.gaussian_lazy import GaussianLazyDict, resolve_gaussian_detail_payload
    from molecule_editor.core.ux_responsiveness import flush_ux_responsiveness_summary, reset_ux_responsiveness_for_tests

    reset_ux_responsiveness_for_tests()
    calls: list[str] = []
    payload = GaussianLazyDict(
        "job.log",
        0,
        10,
        "orbital_analysis",
        extra={"source": "Gaussian log"},
        resolver=lambda *args: calls.append("dict") or {"source": "Gaussian log", "orbitals": [{"index": 1}]},
    )
    resolved = resolve_gaussian_detail_payload(payload, detail="mo_energy_table", section="orbital_analysis")
    summary = flush_ux_responsiveness_summary()

    assert calls == ["dict"]
    assert payload.is_resolved
    assert resolved["orbitals"] == [{"index": 1}]
    assert "gaussian_detail_resolve" in summary.get("inputs", {})
