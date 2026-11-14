from pathlib import Path


def test_unconnected_occupancy_and_esp_controls_are_not_exposed() -> None:
    source = Path("molecule_editor/gui/preferences/pages.py").read_text(encoding="utf-8")
    assert '"Occupancy threshold"' not in source
    assert 'program-generated ESP Cubeを優先' not in source


def test_remote_owned_formchk_cubegen_are_not_exposed_as_local_program_paths() -> None:
    source = Path("molecule_editor/gui/preferences/pages.py").read_text(encoding="utf-8")
    fields = source.split("class ProgramPage", 1)[1].split("class RemotePage", 1)[0]
    assert '("formchk","formchk_command")' not in fields
    assert '("cubegen","cubegen_command")' not in fields


def _qt_app():
    import os
    import pytest

    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtWidgets

    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_hidden_legacy_or_unconnected_values_are_preserved_by_pages() -> None:
    _qt_app()
    from molecule_editor.core.preferences import CrystalDisplayPreferences, ProgramPathPreferences, VolumeDefaultPreferences
    from molecule_editor.gui.preferences.pages import CrystalPage, ProgramPage, VolumePage

    program_page = ProgramPage(ProgramPathPreferences(formchk_command="remote-formchk", cubegen_command="remote-cubegen"))
    volume_page = VolumePage(VolumeDefaultPreferences(prefer_program_esp_cube=False))
    crystal_page = CrystalPage(CrystalDisplayPreferences(occupancy_threshold=0.73))
    try:
        assert program_page.value().formchk_command == "remote-formchk"
        assert program_page.value().cubegen_command == "remote-cubegen"
        assert volume_page.value().prefer_program_esp_cube is False
        assert crystal_page.value().occupancy_threshold == 0.73
    finally:
        program_page.deleteLater()
        volume_page.deleteLater()
        crystal_page.deleteLater()
