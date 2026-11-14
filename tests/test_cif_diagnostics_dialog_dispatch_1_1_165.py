from __future__ import annotations

from types import SimpleNamespace

from molecule_editor.core.models import Molecule
from molecule_editor.gui.crystal.lazy_dialog_mixins import LazyCrystalDialogMixin


class _StatusBar:
    def __init__(self) -> None:
        self.messages: list[tuple[str, int]] = []

    def showMessage(self, message: str, timeout: int = 0) -> None:  # Qt-compatible name
        self.messages.append((message, int(timeout)))


class _CrystalDialogHost(LazyCrystalDialogMixin):
    def __init__(self, mol: Molecule) -> None:
        self.view = SimpleNamespace(molecule=mol)
        self._status_bar = _StatusBar()

    def _is_crystal_molecule(self, mol: Molecule | None = None) -> bool:
        return True

    def statusBar(self) -> _StatusBar:  # Qt-compatible name
        return self._status_bar


def _diagnostic_molecule() -> Molecule:
    return Molecule(
        name="diagnostic.cif",
        path="diagnostic.cif",
        atoms=[],
        source_format="cif",
        metadata={
            "cif_diagnostics_report": {
                "name": "diagnostic.cif",
                "diagnostics": [
                    {
                        "severity": "warning",
                        "code": "cif.test",
                        "message": "synthetic diagnostic",
                        "section": "CIF",
                    }
                ],
                "diagnostic_count": 1,
            }
        },
    )


def test_cif_diagnostics_dialog_dispatch_uses_lazy_text_forwarder() -> None:
    host = _CrystalDialogHost(_diagnostic_molecule())

    host.show_crystal_read_warnings()

    assert host._status_bar.messages
    message, timeout = host._status_bar.messages[-1]
    assert "CIF診断" in message
    assert "CIF diagnostics: diagnostic.cif" in message
    assert timeout == 5000
