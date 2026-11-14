from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / "docs/user/troubleshooting.md").read_text(encoding="utf-8")


def test_troubleshooting_is_general_entry_page_not_only_pip_launcher_note():
    assert TEXT.startswith("# Molevia トラブルシューティング")
    for heading in (
        "起動",
        "ファイル",
        "Gaussian",
        "3D",
        "C++",
        "Remote",
        "pip版ランチャー",
    ):
        assert heading.casefold() in TEXT.casefold()
    assert "ヘルプ > 診断情報..." in TEXT
