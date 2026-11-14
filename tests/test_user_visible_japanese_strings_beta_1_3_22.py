from __future__ import annotations

from pathlib import Path

from molecule_editor.core.calculation_input import GaussianOptions, JobType
from molecule_editor.core.calculation_templates import built_in_calculation_templates
from molecule_editor.core.gaussian_keyword_dictionary import analyze_route_keywords, keyword_tooltip_text
from molecule_editor.core.gaussian_route_builder import build_gaussian_route, default_route_templates
from molecule_editor.core.remote_profiles import RemoteProfile
from molecule_editor.gui.remote_profile_dialog_model import RemoteProfileManagerModel


def _contains_japanese(text: str) -> bool:
    return any("ぁ" <= ch <= "ん" or "ァ" <= ch <= "ヶ" or "一" <= ch <= "龯" for ch in text)


def test_remote_profile_validation_messages_are_japanese() -> None:
    profile = RemoteProfile(
        name="",
        host="cluster.example.jp",
        remote_workdir="",
        port=22,
        environment_lines=("export PASSWORD=secret",),
        program_commands={"gaussian": ""},
    )
    result = RemoteProfileManagerModel([profile]).validate(profile)
    text = result.message()
    assert "エラー:" in text
    assert "警告:" in text
    assert "Profile name is empty" not in text
    assert "Example placeholder host" not in text
    assert "Environment lines contain" not in text
    assert _contains_japanese(text)


def test_gaussian_keyword_help_and_validation_explanations_are_japanese() -> None:
    tooltip = keyword_tooltip_text("Opt")
    assert "構造最適化" in tooltip
    assert "例:" in tooltip
    assert "Geometry optimization" not in tooltip
    assert "Examples:" not in tooltip

    unknown = keyword_tooltip_text("CustomKeyword")
    assert "ユーザー定義" in unknown or "高度な" in unknown

    issues = analyze_route_keywords(["CustomMethod/6-31G(d)", "Geom=Check"])
    assert issues
    assert all(_contains_japanese(issue.message) for issue in issues)


def test_route_builder_summary_uses_japanese_validation_labels() -> None:
    result = build_gaussian_route(JobType.ENERGY, GaussianOptions(method="", basis=""))
    text = result.summary_text()
    assert "検証:" in text
    assert "Validation:" not in text
    assert "警告" in text or "情報" in text or "エラー" in text


def test_builtin_calculation_template_descriptions_are_japanese() -> None:
    templates = built_in_calculation_templates().values()
    assert templates
    for template in templates:
        assert _contains_japanese(template.description), template.template_id
        assert " template" not in template.description.lower()


def test_route_template_descriptions_are_japanese() -> None:
    templates = default_route_templates()
    assert templates
    for template in templates:
        assert _contains_japanese(template.description), template.template_id


def test_gaussian_route_builder_direct_labels_are_localized() -> None:
    source = (Path(__file__).resolve().parents[1] / "molecule_editor/gui/calculation_setup/gaussian_route_builder.py").read_text(encoding="utf-8")
    assert "テンプレートを適用" in source
    assert "追加するGaussianキーワード" in source
    assert "最適化構造後のTD" in source
    assert "Template適用" not in source


def test_remote_profile_dialog_file_actions_are_japanese() -> None:
    source = (Path(__file__).resolve().parents[1] / "molecule_editor/gui/remote_profile_dialog.py").read_text(encoding="utf-8")
    assert "リモートプロファイルを読み込み" in source
    assert "リモートプロファイルを保存" in source
    assert "Remote profilesを読み込み" not in source
