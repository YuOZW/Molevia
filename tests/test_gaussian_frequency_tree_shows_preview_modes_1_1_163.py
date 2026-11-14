from __future__ import annotations

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.main_window_constants import FREQUENCY_ROLE
from tests.test_tree_summary_lazy_1_1_103 import _DummyWindow, qapp  # noqa: F401


class _ExplodingLazyList(list):
    molevia_lazy_list = True
    is_resolved = False

    def __bool__(self):  # noqa: ANN204
        raise AssertionError("lazy Gaussian frequencies must not be resolved during tree build")

    def __iter__(self):  # noqa: ANN204
        raise AssertionError("lazy Gaussian frequencies must not be iterated during tree build")

    def __len__(self):  # noqa: ANN204
        raise AssertionError("lazy Gaussian frequencies must not be sized during tree build")


def test_gaussian_frequency_tree_shows_three_preview_modes_without_resolving_lazy_list(qapp) -> None:  # noqa: ANN001
    window = _DummyWindow()
    preview = [
        {"index": 1, "frequency": -125.0, "summary": "mode 1"},
        {"index": 2, "frequency": 1595.0, "summary": "mode 2"},
        {"index": 3, "frequency": 3657.0, "summary": "mode 3"},
    ]
    mol = Molecule(
        name="freq",
        path="freq.out",
        atoms=[Atom("O", 0.0, 0.0, 0.0)],
        source_format="gaussian_log",
        metadata={
            "job_index": 1,
            "job_type": "振動数計算",
            "tree_kind": "gaussian_job_final",
            "frequencies": _ExplodingLazyList(),
            "frequency_preview_modes": preview,
            "frequency_preview_limit": 3,
            "frequency_preview_truncated": True,
        },
    )

    window._add_file_group("freq.out", [mol], activate=False)

    file_item = window.tree.topLevelItem(0)
    job_item = file_item.child(0)
    labels = [job_item.child(i).text(0) for i in range(job_item.childCount())]
    assert "Freq.1: -125.0000" in labels
    assert "Freq.2: 1595.0000" in labels
    assert "Freq.3: 3657.0000" in labels
    assert not any("残りの振動モード" in label for label in labels)

    preview_items = [job_item.child(i) for i in range(job_item.childCount()) if job_item.child(i).data(0, FREQUENCY_ROLE)]
    assert [item.data(0, FREQUENCY_ROLE)["index"] for item in preview_items] == [1, 2, 3]
