from __future__ import annotations

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.calculation_browser.actions import CalculationBrowserDialogActionsMixin


class _ExplodingLazyList(list):
    molevia_lazy_list = True
    is_resolved = False

    def __bool__(self):  # noqa: ANN204
        raise AssertionError("frequency lazy list must not be truth-tested for preview availability")

    def __iter__(self):  # noqa: ANN204
        raise AssertionError("frequency lazy list must not be iterated for preview availability")

    def __len__(self):  # noqa: ANN204
        raise AssertionError("frequency lazy list must not be sized for preview availability")


class _FrequencyWindow(CalculationBrowserDialogActionsMixin):
    def _job_molecules_for(self, mol):  # noqa: ANN001, ANN201
        return [mol]


def test_frequencies_for_current_job_uses_preview_when_full_list_is_lazy() -> None:
    mol = Molecule(
        name="freq",
        path="freq.out",
        atoms=[Atom("H", 0.0, 0.0, 0.0)],
        source_format="gaussian_log",
        metadata={
            "frequencies": _ExplodingLazyList(),
            "frequency_preview_modes": [
                {"index": 1, "frequency": 100.0},
                {"index": 2, "frequency": 200.0},
                {"index": 3, "frequency": 300.0},
            ],
        },
    )

    assert _FrequencyWindow()._frequencies_for_current_job(mol) == mol.metadata["frequency_preview_modes"]
