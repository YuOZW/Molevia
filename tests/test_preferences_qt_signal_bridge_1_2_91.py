from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_preferences_page_adapts_value_signals_to_zero_argument_changed_signal() -> None:
    text = (ROOT / "molecule_editor/gui/preferences/page_base.py").read_text(encoding="utf-8")
    assert "signal.connect(self._on_widget_changed)" in text
    assert "def _on_widget_changed(self, *_args)" in text
    assert "signal.connect(self.changed.emit)" not in text


def test_app_main_tests_do_not_install_process_global_exception_hook() -> None:
    for relative in ("tests/test_app_startup_dispatch.py", "tests/test_startup_splash.py"):
        text = (ROOT / relative).read_text(encoding="utf-8")
        assert 'monkeypatch.setattr(app_module, "install_exception_hook", lambda: None)' in text
