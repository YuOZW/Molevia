from molecule_editor.core.help_topics import read_help_topic, resolve_help_topic
from molecule_editor.version import APP_VERSION, APP_VERSION_LABEL

CURRENT_RELEASE = f"releases/{'.'.join(APP_VERSION.split('.')[:2])}/{APP_VERSION}.md"


def test_current_release_notes_topic_tracks_current_beta():
    topic = resolve_help_topic("release_notes")
    assert topic.relative_path == CURRENT_RELEASE
    text = read_help_topic("release_notes")
    assert APP_VERSION_LABEL in text
