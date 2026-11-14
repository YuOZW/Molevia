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


def test_frequency_preview_tree_hides_remaining_modes_placeholder(qapp) -> None:  # noqa: ANN001
    window = _DummyWindow()
    preview = [
        {"index": 1, "frequency": 100.0, "summary": "mode 1"},
        {"index": 2, "frequency": 200.0, "summary": "mode 2"},
        {"index": 3, "frequency": 300.0, "summary": "mode 3"},
    ]
    mol = Molecule(
        name="freq",
        path="freq.log",
        atoms=[Atom("H", 0.0, 0.0, 0.0)],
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

    window._add_file_group("freq.log", [mol], activate=False)

    job_item = window.tree.topLevelItem(0).child(0)
    labels = [job_item.child(i).text(0) for i in range(job_item.childCount())]
    assert labels == ["Freq.1: 100.0000", "Freq.2: 200.0000", "Freq.3: 300.0000"]
    assert not any("残りの振動モード" in label for label in labels)
    assert [
        job_item.child(i).data(0, FREQUENCY_ROLE)["index"]
        for i in range(job_item.childCount())
    ] == [1, 2, 3]
