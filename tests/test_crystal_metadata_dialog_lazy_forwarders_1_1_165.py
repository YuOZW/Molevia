from __future__ import annotations

from molecule_editor.gui.crystal.lazy_dialog_mixins import LazyCrystalDialogMixin


def test_lazy_crystal_dialog_mixin_exposes_crystal_text_dialog_forwarder() -> None:
    assert hasattr(LazyCrystalDialogMixin, "_show_crystal_text_dialog")


def test_crystal_metadata_dispatch_methods_are_lazily_exposed() -> None:
    assert hasattr(LazyCrystalDialogMixin, "show_crystal_read_warnings")
    assert hasattr(LazyCrystalDialogMixin, "show_crystal_metadata_dialog")
