from __future__ import annotations

from pathlib import Path

from tools.audit_user_visible_strings import audit_user_visible_strings

ROOT = Path(__file__).resolve().parents[1]


def test_known_user_visible_english_and_mixed_english_are_removed() -> None:
    findings = audit_user_visible_strings(ROOT)
    assert not findings, "\n".join(item.display() for item in findings)


def test_preferences_use_japanese_explanatory_labels() -> None:
    text = (ROOT / "molecule_editor/gui/preferences/pages.py").read_text(encoding="utf-8")
    for phrase in (
        "PDBの残基情報を保持する",
        "SDFのプロパティフィールドを保持する",
        "主要成分のみ",
        "単位胞フレーム",
    ):
        assert phrase in text


def test_remote_profile_and_submit_ui_use_japanese_explanations() -> None:
    profile = (ROOT / "molecule_editor/gui/remote_profile_dialog.py").read_text(encoding="utf-8")
    submit = (ROOT / "molecule_editor/gui/remote_submit_preview.py").read_text(encoding="utf-8")
    for phrase in ("リモートプロファイル管理", "環境設定コマンド", "プログラム実行コマンド", "検証結果"):
        assert phrase in profile
    for phrase in ("リモート投入プレビュー", "概要", "投入スクリプト", "追加ファイル"):
        assert phrase in submit


def test_help_documents_start_with_japanese_user_facing_titles() -> None:
    expected = {
        "keyboard_shortcuts.md": "# Molevia キーボードショートカット",
        "known_limitations.md": "# Molevia beta の既知の制限事項",
        "quick_start.md": "# Molevia クイックスタート",
        "troubleshooting.md": "# Molevia トラブルシューティング",
        "user_manual.md": "# Molevia ユーザーマニュアル",
    }
    for name, heading in expected.items():
        text = (ROOT / "docs/user" / name).read_text(encoding="utf-8")
        assert text.startswith(heading)


def test_result_dashboard_uses_japanese_titles_with_english_lookup_compatibility() -> None:
    from molecule_editor.core.models import Atom, Molecule
    from molecule_editor.gui.result_dashboard import result_dashboard_model_from_molecule

    mol = Molecule(
        "calc",
        "calc.log",
        [Atom("H", 0.0, 0.0, 0.0)],
        metadata={"program_id": "gaussian", "latest_energy_hartree": -1.0},
    )
    model = result_dashboard_model_from_molecule(mol)
    titles = {section.title for section in model.sections}
    assert "概要" in titles
    assert "最終構造" in titles
    assert "エネルギー推移" in titles
    assert model.section("Summary").title == "概要"
    assert model.section("Final structure").title == "最終構造"
    assert model.export_bundle().get("energy_timeline.tsv") is not None


def test_common_mixed_english_ui_labels_are_replaced() -> None:
    main = (ROOT / "molecule_editor/gui/main_window.py").read_text(encoding="utf-8")
    tools = (ROOT / "molecule_editor/gui/calculation_browser/tool_area.py").read_text(encoding="utf-8")
    cube = (ROOT / "molecule_editor/gui/cube_math_dialog.py").read_text(encoding="utf-8")
    assert "統合結果ダッシュボード" in main
    assert "ジョブダッシュボードを読み込み中" in main
    assert "トラジェクトリのフレーム" in main
    assert "統合結果ダッシュボード" in tools
    assert "結果をボリューム管理へ追加" in cube
