from __future__ import annotations

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.main_window_constants import TREE_KIND_ROLE
from tests.test_tree_summary_lazy_1_1_103 import _DummyWindow, qapp  # noqa: F401


class _ExplodingLazyList(list):
    molevia_lazy_list = True
    is_resolved = False

    def __bool__(self):  # noqa: ANN204
        raise AssertionError("lazy TD states must not be resolved during tree build")

    def __iter__(self):  # noqa: ANN204
        raise AssertionError("lazy TD states must not be iterated during tree build")

    def __len__(self):  # noqa: ANN204
        raise AssertionError("lazy TD states must not be sized during tree build")


def test_td_dft_lazy_tree_label_is_short_without_detail_suffix(qapp) -> None:  # noqa: ANN001
    window = _DummyWindow()
    mol = Molecule(
        name="td",
        path="td.log",
        atoms=[Atom("H", 0.0, 0.0, 0.0)],
        source_format="gaussian_log",
        metadata={
            "job_index": 1,
            "job_type": "TD-DFT",
            "tree_kind": "gaussian_job_final",
            "td_states": _ExplodingLazyList(),
        },
    )

    window._add_file_group("td.log", [mol], activate=False)

    job_item = window.tree.topLevelItem(0).child(0)
    labels = [job_item.child(i).text(0) for i in range(job_item.childCount())]
    assert "TD-DFT励起状態" in labels
    assert not any("詳細表示で読み込み" in label for label in labels)
    td_item = job_item.child(labels.index("TD-DFT励起状態"))
    assert td_item.data(0, TREE_KIND_ROLE) == "gaussian_td_states_deferred"
