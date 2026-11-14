from __future__ import annotations

from molecule_editor.core.gaussian_lazy import (
    GaussianLazyDict,
    GaussianLazyList,
    GaussianLazyText,
    clear_gaussian_lazy_cache_for_tests,
)


def test_gaussian_lazy_list_uses_shared_memoized_payload() -> None:
    clear_gaussian_lazy_cache_for_tests()
    calls = {"count": 0}

    def resolver(*_args):  # noqa: ANN001, ANN202
        calls["count"] += 1
        return [{"frequency": 100.0}]

    first = GaussianLazyList("job.log", 1, 20, "frequencies", resolver=resolver)
    second = GaussianLazyList("job.log", 1, 20, "frequencies", resolver=resolver)

    assert len(first) == 1
    assert len(second) == 1
    assert calls["count"] == 1


def test_gaussian_lazy_dict_uses_shared_memoized_payload_for_same_extra() -> None:
    clear_gaussian_lazy_cache_for_tests()
    calls = {"count": 0}

    def resolver(*_args):  # noqa: ANN001, ANN202
        calls["count"] += 1
        return {"orbitals": [1, 2], "source": "gaussian_log"}

    first = GaussianLazyDict("job.log", 1, 20, "orbital_analysis", extra={"total_energy_hartree": -1.0}, resolver=resolver)
    second = GaussianLazyDict("job.log", 1, 20, "orbital_analysis", extra={"total_energy_hartree": -1.0}, resolver=resolver)

    assert first["orbitals"] == [1, 2]
    assert second["orbitals"] == [1, 2]
    assert calls["count"] == 1


def test_gaussian_lazy_text_uses_shared_memoized_payload() -> None:
    clear_gaussian_lazy_cache_for_tests()
    calls = {"count": 0}

    def resolver(*_args):  # noqa: ANN001, ANN202
        calls["count"] += 1
        return "SCF history"

    first = GaussianLazyText("job.log", 1, 20, "scf_history", resolver=resolver)
    second = GaussianLazyText("job.log", 1, 20, "scf_history", resolver=resolver)

    assert str(first) == "SCF history"
    assert str(second) == "SCF history"
    assert calls["count"] == 1


def test_gaussian_orbital_analysis_heavy_parse_is_shared_even_when_step_energy_differs(monkeypatch, tmp_path) -> None:
    from molecule_editor.core import gaussian_log as glog

    path = tmp_path / "job.log"
    path.write_text("dummy", encoding="utf-8")
    glog._clear_gaussian_log_lazy_base_caches_for_tests()
    calls = {"count": 0}

    def parse_once(_lines, _start, _end):  # noqa: ANN001, ANN202
        calls["count"] += 1
        return {"orbitals": [1, 2], "source": "gaussian_log"}

    monkeypatch.setattr(glog, "_orbital_analysis_from_log", parse_once)

    first = glog._lazy_gaussian_dict(str(path), 0, 1, "orbital_analysis", job_type="構造最適化", extra={"total_energy_hartree": -1.0})
    second = glog._lazy_gaussian_dict(str(path), 0, 1, "orbital_analysis", job_type="構造最適化", extra={"total_energy_hartree": -2.0})

    assert first["total_energy_hartree"] == -1.0
    assert second["total_energy_hartree"] == -2.0
    assert first["orbitals"] == [1, 2]
    assert second["orbitals"] == [1, 2]
    assert calls["count"] == 1
