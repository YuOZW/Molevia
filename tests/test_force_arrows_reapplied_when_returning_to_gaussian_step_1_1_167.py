from __future__ import annotations

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.gui.main_window_constants import TREE_KIND_ROLE


def _gaussian_step() -> Molecule:
    mol = Molecule(
        name="step-1",
        path="/calc.log",
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.2, 0.0, 0.0)],
        bonds=[Bond(0, 1, 1)],
        source_format="gaussian_log",
    )
    mol.metadata["job_type"] = "構造最適化"
    mol.metadata["forces_hartree_per_bohr"] = [(0.1, 0.0, 0.0), (0.0, 0.2, 0.0)]
    return mol


class _Item:
    def data(self, column: int, role: int):
        if role == TREE_KIND_ROLE:
            return "gaussian_step"
        return None


class _Tree:
    def currentItem(self):  # noqa: N802 - Qt API spelling
        return _Item()


class _View:
    def __init__(self, mol: Molecule) -> None:
        self.molecule = mol
        self.set_calls: list[dict[str, object]] = []
        self.clear_calls = 0

    def set_force_arrows(self, forces, *, visible: bool, scale_mode: str, absolute_scale: float, max_length: float) -> None:
        self.set_calls.append(
            {
                "forces": list(forces),
                "visible": visible,
                "scale_mode": scale_mode,
                "absolute_scale": absolute_scale,
                "max_length": max_length,
            }
        )

    def clear_force_arrows(self) -> None:
        self.clear_calls += 1


class _Window:
    from molecule_editor.gui.main_window_calculation_browser import CalculationBrowserMixin

    _apply_current_force_arrows = CalculationBrowserMixin._apply_current_force_arrows


def test_force_arrows_enabled_preference_reapplies_on_gaussian_step() -> None:
    mol = _gaussian_step()
    window = _Window()
    window.view = _View(mol)
    window.tree = _Tree()
    window._force_arrows_enabled = True
    window._force_arrow_scale_mode = "absolute"
    window._force_arrow_absolute_scale = 2.5
    window._force_arrow_max_length = 7.5

    window._apply_current_force_arrows()

    assert window.view.clear_calls == 0
    assert window.view.set_calls == [
        {
            "forces": [(0.1, 0.0, 0.0), (0.0, 0.2, 0.0)],
            "visible": True,
            "scale_mode": "absolute",
            "absolute_scale": 2.5,
            "max_length": 7.5,
        }
    ]
