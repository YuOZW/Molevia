from pathlib import Path

from molecule_editor.core.help_topics import read_help_topic, resolve_help_topic
from molecule_editor.version import APP_VERSION, APP_VERSION_LABEL

ROOT = Path(__file__).resolve().parents[1]
CURRENT_RELEASE = f"releases/{'.'.join(APP_VERSION.split('.')[:2])}/{APP_VERSION}.md"
MENUS = (ROOT / "molecule_editor/gui/main_window_menus.py").read_text(encoding="utf-8")
ACTIONS = (ROOT / "molecule_editor/gui/main_window_actions.py").read_text(encoding="utf-8")
MANIFEST = (ROOT / "docs/docs_manifest.toml").read_text(encoding="utf-8")


def test_release_notes_and_license_are_help_topics():
    assert resolve_help_topic("release_notes").relative_path == CURRENT_RELEASE
    assert resolve_help_topic("license_and_third_party").relative_path == "user/license_and_third_party.md"
    assert APP_VERSION_LABEL in read_help_topic("release_notes")
    assert "サードパーティ" in read_help_topic("license_and_third_party")


def test_help_menu_exposes_product_information_before_about():
    block = MENUS.split('help_menu = self.menuBar().addMenu("ヘルプ")', 1)[1]
    assert block.index("release_notes_action") < block.index("about_action")
    assert block.index("license_info_action") < block.index("about_action")
    assert "release_notes_action" in ACTIONS and "license_info_action" in ACTIONS


def test_runtime_help_manifest_packages_product_information():
    assert '"user/license_and_third_party.md"' in MANIFEST
    assert f'"{CURRENT_RELEASE}"' in MANIFEST
