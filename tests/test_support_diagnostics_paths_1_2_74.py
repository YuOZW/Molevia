from molecule_editor.core.support_diagnostics import support_log_information


def test_support_log_information_is_copyable_without_qt():
    info = support_log_information()
    assert "Application log directory" in info
    assert "Performance trace" in info
    assert "UX trace" in info
    assert isinstance(info["Application log directory"], str)
