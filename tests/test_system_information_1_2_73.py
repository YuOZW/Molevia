from molecule_editor.core.system_information import collect_system_information, system_information_text
from molecule_editor.version import APP_VERSION_LABEL


def test_system_information_contains_current_molevia_and_runtime_fields():
    info = collect_system_information()
    assert info["Molevia"] == APP_VERSION_LABEL
    for key in ("OS", "Python", "PySide6", "VTK", "NumPy", "Native backend"):
        assert key in info
    text = system_information_text(info)
    assert f"Molevia: {APP_VERSION_LABEL}" in text and "Native backend:" in text
