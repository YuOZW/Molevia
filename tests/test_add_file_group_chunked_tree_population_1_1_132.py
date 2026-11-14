from __future__ import annotations

from pathlib import Path

from PySide6 import QtCore

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.main_window_constants import TREE_KIND_ROLE, TREE_POPULATION_ROLE
from tests.test_tree_summary_lazy_1_1_103 import _DummyWindow, qapp  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


class _ChunkWindow(_DummyWindow):
    def __init__(self) -> None:
        super().__init__()
        self.displayed: list[Molecule] = []
        self._file_tree_population_chunk_threshold_value = 10
        self._file_tree_population_chunk_size_value = 7

    def _display_molecule_from_tree(self, mol, reset_camera=False):  # noqa: ANN001, ANN201
        self.displayed.append(mol)


def _gaussian_step(step: int, *, job_type: str = "構造最適化", extra: dict | None = None) -> Molecule:
    metadata = {
        "job_index": 1,
        "job_type": job_type,
        "optimization_step": step,
        "latest_energy_hartree": -float(step),
    }
    if extra:
        metadata.update(extra)
    return Molecule(
        name=f"step{step}",
        path="big.out",
        atoms=[Atom("H", 0, 0, float(step))],
        source_format="gaussian_log",
        metadata=metadata,
    )


def _count_kind(item, kind: str) -> int:  # noqa: ANN001
    total = 0
    for i in range(item.childCount()):
        child = item.child(i)
        if child.data(0, TREE_KIND_ROLE) == kind:
            total += 1
        total += _count_kind(child, kind)
    return total


def test_large_gaussian_step_tree_population_is_deferred_and_chunked(qapp) -> None:  # noqa: ANN001
    window = _ChunkWindow()
    mols = [_gaussian_step(i) for i in range(1, 41)]

    window._add_file_group("big.out", mols, activate=False)

    file_item = window.tree.topLevelItem(0)
    job_item = file_item.child(0)
    assert job_item is not None
    assert job_item.childCount() < 20
    marker_items = [job_item.child(i) for i in range(job_item.childCount()) if job_item.child(i).data(0, TREE_POPULATION_ROLE) == "pending"]
    assert marker_items
    assert getattr(window, "_pending_file_tree_population_jobs", [])
    assert _count_kind(job_item, "gaussian_step") == 0

    window._drain_pending_file_tree_population_for_tests()

    assert not getattr(window, "_pending_file_tree_population_jobs", [])
    assert _count_kind(job_item, "gaussian_step") == len(mols)
    assert all(job_item.child(i).data(0, TREE_POPULATION_ROLE) != "pending" for i in range(job_item.childCount()))


def test_file_open_first_structure_visible_before_full_tree_population(qapp) -> None:  # noqa: ANN001
    window = _ChunkWindow()
    mols = [_gaussian_step(i) for i in range(1, 31)]

    window._add_file_group("big.out", mols, activate=True)

    assert window.displayed
    assert window.displayed[-1] is mols[-1]
    assert getattr(window, "_pending_file_tree_population_jobs", [])
    file_item = window.tree.topLevelItem(0)
    job_item = file_item.child(0)
    assert _count_kind(job_item, "gaussian_step") < len(mols)

    window._drain_pending_file_tree_population_for_tests()
    assert _count_kind(job_item, "gaussian_step") == len(mols)


class _ExplodingLazyList(list):
    molevia_lazy_list = True

    def __bool__(self):  # noqa: ANN204
        raise AssertionError("lazy Gaussian list must not be resolved during tree population")

    def __iter__(self):  # noqa: ANN204
        raise AssertionError("lazy Gaussian list must not be iterated during tree population")

    def __len__(self):  # noqa: ANN204
        raise AssertionError("lazy Gaussian list must not be sized during tree population")


def test_lazy_gaussian_frequency_and_td_lists_are_not_resolved_during_file_tree_build(qapp) -> None:  # noqa: ANN001
    window = _ChunkWindow()
    mol = _gaussian_step(
        1,
        job_type="振動数計算",
        extra={"frequencies": _ExplodingLazyList(), "td_states": _ExplodingLazyList()},
    )

    window._add_file_group("freq.out", [mol], activate=False)

    file_item = window.tree.topLevelItem(0)
    job_item = file_item.child(0)
    labels = [job_item.child(i).text(0) for i in range(job_item.childCount())]
    assert any("振動モード" in label for label in labels)
    assert any("TD-DFT" in label for label in labels)


def test_tree_population_chunking_static_contract() -> None:
    source = (ROOT / "molecule_editor" / "gui" / "main_window_file_tree.py").read_text(encoding="utf-8")
    assert "file_tree_population_deferred" in source
    assert "file_tree_population_chunk_added" in source
    assert "file_tree_population_complete" in source
    assert "_pending_file_tree_population_jobs" in source
    assert "ux_input_visual_commit_requested" in source
    assert "ux_input_visual_commit_done" in source
    assert "molevia_lazy_list" in source
