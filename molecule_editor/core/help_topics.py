from __future__ import annotations

"""Local Help topic registry, search, and context routing.

User-facing Help prose lives in ``docs/user`` (or its packaged copy). This
module owns stable metadata and lightweight lookup/search helpers so GUI
modules do not duplicate manual text.
"""

from dataclasses import asdict, dataclass
from pathlib import Path

from molecule_editor.version import APP_VERSION


@dataclass(frozen=True)
class HelpTopic:
    topic_id: str
    title: str
    relative_path: str
    anchors: tuple[str, ...] = ()
    category: str = "その他"
    navigation_title: str = ""
    order: int = 100
    search_terms: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    @property
    def display_title(self) -> str:
        return self.navigation_title or self.title


@dataclass(frozen=True)
class HelpSearchResult:
    topic_id: str
    title: str
    category: str
    score: int
    excerpt: str = ""


def docs_root() -> Path:
    source_docs = Path(__file__).resolve().parents[2] / "docs"
    if source_docs.exists():
        return source_docs
    return Path(__file__).resolve().parents[1] / "docs"


def _current_release_path() -> str:
    major, minor, _patch = APP_VERSION.split(".", 2)
    return f"releases/{major}.{minor}/{APP_VERSION}.md"


def builtin_help_topics() -> dict[str, HelpTopic]:
    topics = (
        HelpTopic("quick_start", "Molevia Quick Start Tutorial", "user/quick_start.md", category="はじめに", navigation_title="クイックスタート", order=10, search_terms=("start", "getting started", "開始")),
        HelpTopic("user_manual", "Molevia user manual", "user/user_manual.md", category="はじめに", navigation_title="ユーザーマニュアル", order=20, search_terms=("manual", "overview", "使い方")),
        HelpTopic("keyboard_shortcuts", "Molevia keyboard shortcuts", "user/keyboard_shortcuts.md", category="はじめに", navigation_title="キーボードショートカット", order=30, search_terms=("key", "mouse", "shortcut", "操作")),
        HelpTopic("molecule_editing", "Molecule editing", "user/tutorials/molecule_editing.md", category="分子編集", navigation_title="分子の作成・編集", order=100, search_terms=("builder", "atom", "bond", "fragment", "編集")),
        HelpTopic("calculation_setup", "Calculation input setup", "user/tutorials/calculation_setup.md", category="計算", navigation_title="計算入力の作成", order=200, search_terms=("input", "gaussian input", "route", "計算セットアップ")),
        HelpTopic("remote_gaussian", "Remote Gaussian workflow", "user/tutorials/remote_gaussian.md", category="計算", navigation_title="Remote Gaussian", order=210, search_terms=("ssh", "slurm", "pbs", "remote")),
        HelpTopic("xtb", "xTB workflow", "user/tutorials/xtb_workflow.md", category="計算", navigation_title="xTB", order=220),
        HelpTopic("psi4", "PSI4 workflow", "user/tutorials/psi4_workflow.md", category="計算", navigation_title="PSI4", order=230),
        HelpTopic("lammps", "LAMMPS workflow", "user/tutorials/lammps_workflow.md", category="計算", navigation_title="LAMMPS", order=240),
        HelpTopic("workflow_help", "Molevia workflow help", "user/workflow_help.md", category="計算結果", navigation_title="ワークフロー概要", order=300, search_terms=("workflow", "result", "trajectory")),
        HelpTopic("gaussian_results", "Gaussian calculation results", "user/tutorials/gaussian_results.md", category="計算結果", navigation_title="Gaussian計算結果", order=310, search_terms=("log", "fchk", "frequency", "td-dft", "orbital", "spectrum", "結果")),
        HelpTopic("cube_esp_surface", "Cube / ESP / surface workflow", "user/tutorials/cube_esp_surface.md", category="計算結果", navigation_title="Cube / ESP / 等値面", order=320, search_terms=("cube", "esp", "surface", "isosurface", "volume", "mo")),
        HelpTopic("crystal_contacts", "Crystal contacts and packing exploration", "user/tutorials/crystal_contacts.md", category="結晶", navigation_title="結晶構造・分子間相互作用", order=400, search_terms=("cif", "packing", "contact", "hydrogen bond", "結晶")),
        HelpTopic("troubleshooting", "Troubleshooting", "user/troubleshooting.md", category="サポート", navigation_title="トラブルシューティング", order=900, search_terms=("error", "problem", "diagnostic", "問題")),
        HelpTopic("beta_known_limitations", "Molevia beta known limitations", "user/known_limitations.md", category="サポート", navigation_title="既知の制限", order=910, search_terms=("limitation", "unsupported", "制限")),
        HelpTopic("release_notes", "Molevia release notes", _current_release_path(), category="製品情報", navigation_title="リリースノート", order=950, search_terms=("release", "version", "変更履歴")),
        HelpTopic("license_and_third_party", "License and third-party information", "user/license_and_third_party.md", category="製品情報", navigation_title="ライセンスとサードパーティ情報", order=960, search_terms=("license", "third-party", "dependency", "ライセンス")),
    )
    return {topic.topic_id: topic for topic in topics}


def help_topics_in_navigation_order() -> tuple[HelpTopic, ...]:
    return tuple(sorted(builtin_help_topics().values(), key=lambda topic: (topic.order, topic.display_title.lower())))


def help_categories() -> tuple[str, ...]:
    categories: list[str] = []
    for topic in help_topics_in_navigation_order():
        if topic.category not in categories:
            categories.append(topic.category)
    return tuple(categories)


def resolve_help_topic(topic_id: str) -> HelpTopic:
    try:
        return builtin_help_topics()[str(topic_id).strip()]
    except KeyError as exc:
        raise KeyError(f"Unknown help topic: {topic_id}") from exc


def help_topic_path(topic_id: str, root: Path | None = None) -> Path:
    topic = resolve_help_topic(topic_id)
    return (root or docs_root()) / topic.relative_path


def read_help_topic(topic_id: str, root: Path | None = None) -> str:
    path = help_topic_path(topic_id, root)
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        topic = resolve_help_topic(topic_id)
        return f"# {topic.title}\n\nHelp file is missing: {topic.relative_path}\n"


def topic_id_for_relative_path(path: str) -> str | None:
    normalized = str(path).replace("\\", "/").lstrip("./")
    candidates = {normalized}
    if normalized.startswith("docs/"):
        candidates.add(normalized[5:])
    if normalized.startswith("../"):
        candidates.add(normalized[3:])
    for topic in builtin_help_topics().values():
        rel = topic.relative_path.replace("\\", "/")
        if rel in candidates or normalized.endswith(rel):
            return topic.topic_id
    return None


def _plain_excerpt(text: str, query: str, *, width: int = 140) -> str:
    compact = " ".join(
        line.strip("# -*`>|\t ")
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("```")
    )
    if not compact:
        return ""
    lower = compact.casefold()
    idx = lower.find(query.casefold())
    if idx < 0:
        return compact[:width].strip()
    start = max(0, idx - width // 3)
    end = min(len(compact), start + width)
    excerpt = compact[start:end].strip()
    if start:
        excerpt = "…" + excerpt
    if end < len(compact):
        excerpt += "…"
    return excerpt


def search_help_topics(query: str, root: Path | None = None) -> tuple[HelpSearchResult, ...]:
    terms = [term.casefold() for term in str(query).split() if term.strip()]
    if not terms:
        return ()
    results: list[HelpSearchResult] = []
    for topic in help_topics_in_navigation_order():
        body = read_help_topic(topic.topic_id, root)
        title_blob = " ".join((topic.title, topic.display_title, topic.category, *topic.search_terms)).casefold()
        body_blob = body.casefold()
        if not all(term in title_blob or term in body_blob for term in terms):
            continue
        score = 0
        for term in terms:
            if term in topic.display_title.casefold():
                score += 12
            elif term in topic.title.casefold():
                score += 10
            if term in " ".join(topic.search_terms).casefold():
                score += 7
            score += min(body_blob.count(term), 6)
        results.append(HelpSearchResult(topic.topic_id, topic.display_title, topic.category, score, _plain_excerpt(body, terms[0])))
    return tuple(sorted(results, key=lambda result: (-result.score, result.title.casefold())))


def context_help_topic(workflow_state: object = None, *, source_format: str = "", program_id: str = "") -> str:
    state = str(getattr(workflow_state, "value", workflow_state) or "").upper()
    source = str(source_format or "").strip().lower()
    program = str(program_id or "").strip().lower()
    if state == "CRYSTAL_VIEWER" or source == "cif":
        return "crystal_contacts"
    if state == "INPUT_SETUP" or source == "gaussian_input":
        return "calculation_setup"
    if state == "BUILDER":
        return "molecule_editing"
    if state == "TRAJECTORY_VIEWER":
        return "workflow_help"
    if state == "RESULT_VIEWER":
        if source in {"cube", "gaussian_fchk", "fchk", "cub"}:
            return "cube_esp_surface"
        if program == "xtb" or source == "xtb_result":
            return "xtb"
        if program == "psi4" or source == "psi4_output":
            return "psi4"
        if program == "lammps" or source in {"lammps_log", "lammps_dump"}:
            return "lammps"
        return "gaussian_results"
    return "quick_start"


def topic_for_error_code(error_code: str) -> str:
    code = str(error_code).strip().lower()
    if "shortcut" in code or "key" in code:
        return "keyboard_shortcuts"
    if "beta" in code or "limitation" in code:
        return "beta_known_limitations"
    if any(key in code for key in ("ssh", "remote", "slurm", "pbs")):
        return "remote_gaussian"
    if "gaussian" in code:
        return "gaussian_results"
    if "xtb" in code:
        return "xtb"
    if "psi4" in code:
        return "psi4"
    if "lammps" in code or "dump" in code:
        return "lammps"
    if "cif" in code or "crystal" in code or "contact" in code:
        return "crystal_contacts"
    if "cube" in code or "esp" in code or "volume" in code:
        return "cube_esp_surface"
    return "quick_start"
