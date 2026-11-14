from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_export_dialogs_use_shared_save_helper() -> None:
    targets = [
        "molecule_editor/gui/calculation_browser/spectrum_panel.py",
        "molecule_editor/gui/plot_widgets.py",
        "molecule_editor/gui/main_window_export_actions.py",
        "molecule_editor/gui/orbital_analysis_dialog.py",
    ]
    for relative in targets:
        text = (ROOT / relative).read_text(encoding="utf-8")
        assert "get_save_file_name(" in text, relative
        assert "QFileDialog.getSaveFileName" not in text, relative


def test_export_default_filenames_are_preserved_when_using_shared_helper() -> None:
    spectrum = (ROOT / "molecule_editor/gui/calculation_browser/spectrum_panel.py").read_text(encoding="utf-8")
    plot = (ROOT / "molecule_editor/gui/plot_widgets.py").read_text(encoding="utf-8")
    orbital = (ROOT / "molecule_editor/gui/orbital_analysis_dialog.py").read_text(encoding="utf-8")
    exports = (ROOT / "molecule_editor/gui/main_window_export_actions.py").read_text(encoding="utf-8")

    assert 'suggested_name="spectrum.png"' in spectrum
    assert 'suggested_name="energy_plot.png"' in plot
    assert "suggested_name=default_name" in orbital
    assert 'suggested_name="molecule.png"' in exports
