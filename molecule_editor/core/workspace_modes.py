from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Sequence

from molecule_editor.core.documents import DocumentKind, document_kind_for_molecule
from molecule_editor.core.models import Molecule


class WorkspaceMode(str, Enum):
    """Top-level UX workspaces used to keep menus and panels coherent."""

    MOLECULE_EDITING = "molecule_editing"
    CALCULATION_RESULT = "calculation_result"
    CRYSTAL = "crystal"
    OVERLAY_COMPARISON = "overlay_comparison"


@dataclass(frozen=True)
class WorkspacePolicy:
    mode: WorkspaceMode
    title: str
    status_hint: str
    visible_tabs: tuple[str, ...]
    enabled_menu_groups: tuple[str, ...]
    primary_tools: tuple[str, ...]
    read_only: bool = False

    def enables(self, group: str) -> bool:
        return group in self.enabled_menu_groups


_WORKSPACE_BY_KIND = {
    DocumentKind.MOLECULE: WorkspaceMode.MOLECULE_EDITING,
    DocumentKind.CALCULATION: WorkspaceMode.CALCULATION_RESULT,
    DocumentKind.CRYSTAL: WorkspaceMode.CRYSTAL,
    DocumentKind.OVERLAY: WorkspaceMode.OVERLAY_COMPARISON,
}

_POLICIES: dict[WorkspaceMode, WorkspacePolicy] = {
    WorkspaceMode.MOLECULE_EDITING: WorkspacePolicy(
        mode=WorkspaceMode.MOLECULE_EDITING,
        title="Molecule editing workspace",
        status_hint="通常分子を編集できます。編集モード/構築モードとツールビューの構造編集を使用します。",
        visible_tabs=("座標情報", "サマリ"),
        enabled_menu_groups=("file", "edit", "view", "tools", "build", "export", "help"),
        primary_tools=("edit_mode", "build_mode", "structure_builder", "quick_clean", "calculation_setup"),
        read_only=False,
    ),
    WorkspaceMode.CALCULATION_RESULT: WorkspacePolicy(
        mode=WorkspaceMode.CALCULATION_RESULT,
        title="Calculation result workspace",
        status_hint="計算結果は読み取り専用です。計算結果タブ、スペクトル、軌道/密度、アニメーションを使用します。",
        visible_tabs=("サマリ", "計算結果", "座標情報"),
        enabled_menu_groups=("file", "view", "calculation", "export", "help"),
        primary_tools=("mo_analysis", "result_tables", "spectra", "animation", "export"),
        read_only=True,
    ),
    WorkspaceMode.CRYSTAL: WorkspacePolicy(
        mode=WorkspaceMode.CRYSTAL,
        title="Crystal workspace",
        status_hint="結晶構造は読み取り専用です。結晶メニューでpacking、相互作用、ADP、XRDを操作します。",
        visible_tabs=("サマリ", "計算結果", "座標情報"),
        enabled_menu_groups=("file", "view", "crystal", "export", "help"),
        primary_tools=("crystal_packing", "interaction_explorer", "void", "xrd", "extract_molecule"),
        read_only=True,
    ),
    WorkspaceMode.OVERLAY_COMPARISON: WorkspacePolicy(
        mode=WorkspaceMode.OVERLAY_COMPARISON,
        title="Overlay/comparison workspace",
        status_hint="複数構造の比較表示です。重ね合わせマネージャとRMSD/差分出力を使用します。",
        visible_tabs=("サマリ", "座標情報"),
        enabled_menu_groups=("file", "view", "overlay", "export", "help"),
        primary_tools=("overlay_manager", "rmsd_report", "difference_vectors", "extract_molecule"),
        read_only=True,
    ),
}


def workspace_mode_for_document_kind(kind: DocumentKind | str | None) -> WorkspaceMode:
    if kind is None:
        return WorkspaceMode.MOLECULE_EDITING
    try:
        resolved = kind if isinstance(kind, DocumentKind) else DocumentKind(str(kind))
    except Exception:
        return WorkspaceMode.MOLECULE_EDITING
    return _WORKSPACE_BY_KIND.get(resolved, WorkspaceMode.MOLECULE_EDITING)


def workspace_policy(mode: WorkspaceMode | str) -> WorkspacePolicy:
    resolved = mode if isinstance(mode, WorkspaceMode) else WorkspaceMode(str(mode))
    return _POLICIES[resolved]


def workspace_policy_for_molecule(mol: Optional[Molecule]) -> WorkspacePolicy:
    if mol is None:
        return workspace_policy(WorkspaceMode.MOLECULE_EDITING)
    return workspace_policy(workspace_mode_for_document_kind(document_kind_for_molecule(mol)))


def workspace_summary_rows() -> list[tuple[str, str, str]]:
    return [(policy.mode.value, policy.title, policy.status_hint) for policy in _POLICIES.values()]


def recommended_first_tab(tab_names: Sequence[str], policy: WorkspacePolicy) -> int:
    for preferred in policy.visible_tabs:
        try:
            return list(tab_names).index(preferred)
        except ValueError:
            continue
    return 0
