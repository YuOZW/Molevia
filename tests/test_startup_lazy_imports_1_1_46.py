from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_crystal_dialog_mixins_are_lazy_dispatched_from_main_window_actions() -> None:
    source = _read("molecule_editor/gui/main_window_crystal_actions.py")
    assert "from molecule_editor.gui.crystal.analysis_dialogs import" not in source
    assert "from molecule_editor.gui.crystal.disorder_dialogs import" not in source
    assert "from molecule_editor.gui.crystal.packing_dialogs import" not in source
    assert "from molecule_editor.gui.crystal.metadata_dialogs import" not in source
    lazy_source = _read("molecule_editor/gui/crystal/lazy_dialog_mixins.py")
    assert "LazyCrystalDialogMixin" in source
    assert "_invoke_crystal_dialog_mixin" in lazy_source
    assert "CrystalAnalysisDialogsMixin" in source
    assert "CrystalDisorderDialogsMixin" in source
    assert "CrystalPackingDialogsMixin" in source


def test_main_window_metadata_dialogs_are_not_imported_at_module_import_time() -> None:
    source = _read("molecule_editor/gui/main_window.py")
    assert "from molecule_editor.gui.crystal.metadata_dialogs import" not in source
    assert "CrystalActionsMixin.show_crystal_read_warnings" in source
    assert "CrystalActionsMixin.show_crystal_metadata_dialog" in source


def test_fchk_cube_preview_generation_is_lazy_in_orbital_analysis_dialog() -> None:
    source = _read("molecule_editor/gui/orbital_analysis_dialog.py")
    header = source.split("class CollapsibleSection", 1)[0]
    assert "from molecule_editor.core.fchk import" not in header
    assert "from molecule_editor.core.fchk import make_fchk_orbital_preview_cube" in source
    assert "from molecule_editor.core.fchk import make_molecule_density_preview_cube" in source


def test_plot_widgets_are_lazy_in_calculation_browser_panels() -> None:
    expected_lazy_imports = {
        "molecule_editor/gui/calculation_browser/spectrum_panel.py": "from molecule_editor.gui.plot_widgets import CombinedSpectrumPlotWidget",
        "molecule_editor/gui/calculation_browser/timeline_panel.py": "from molecule_editor.gui.plot_widgets import SimplePlotWidget",
    }
    for relative, expected_import in expected_lazy_imports.items():
        source = _read(relative)
        header = source.split("class ", 1)[0]
        assert "from molecule_editor.gui.plot_widgets import" not in header
        assert expected_import in source
