from __future__ import annotations

from tests.test_tree_summary_lazy_1_1_103 import _DummyWindow, qapp
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.main_window_constants import SUMMARY_ROLE, TREE_SUMMARY_LAZY_ROLE


class _GaussianWindow(_DummyWindow):
    def __init__(self) -> None:
        super().__init__()
        self.summary_calls = 0

    def _gaussian_item_summary(self, mol, level):  # noqa: ANN001, ANN201
        self.summary_calls += 1
        return f"FULL GAUSSIAN {level} {mol.metadata.get('optimization_step')}"


def _gaussian_step(step: int) -> Molecule:
    return Molecule(
        name=f"step{step}",
        path="job.out",
        atoms=[Atom("H", 0, 0, float(step))],
        source_format="gaussian_log",
        metadata={
            "job_index": 1,
            "job_type": "構造最適化",
            "optimization_step": step,
            "latest_energy_hartree": -float(step),
        },
    )


def test_gaussian_job_and_step_summaries_are_lazy(qapp) -> None:  # noqa: ANN001
    window = _GaussianWindow()
    window._add_file_group("job.out", [_gaussian_step(1), _gaussian_step(2)], activate=False)

    assert window.summary_calls == 0
    file_item = window.tree.topLevelItem(0)
    job_item = file_item.child(0)
    step_item = job_item.child(0)
    assert job_item.data(0, TREE_SUMMARY_LAZY_ROLE) == "gaussian:job"
    assert step_item.data(0, TREE_SUMMARY_LAZY_ROLE) == "gaussian:step"
    assert "FULL GAUSSIAN" not in str(step_item.data(0, SUMMARY_ROLE))

    assert window._resolve_tree_item_summary(step_item) == "FULL GAUSSIAN step 1"
    assert window.summary_calls == 1
    assert step_item.data(0, TREE_SUMMARY_LAZY_ROLE) == ""
