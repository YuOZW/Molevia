from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Molecule
from molecule_editor.core.workspace_modes import (
    WorkspaceMode,
    recommended_first_tab,
    workspace_mode_for_document_kind,
    workspace_policy,
    workspace_policy_for_molecule,
)


def test_workspace_mode_maps_document_kinds() -> None:
    assert workspace_mode_for_document_kind(DocumentKind.MOLECULE) == WorkspaceMode.MOLECULE_EDITING
    assert workspace_mode_for_document_kind(DocumentKind.CALCULATION) == WorkspaceMode.CALCULATION_RESULT
    assert workspace_mode_for_document_kind(DocumentKind.CRYSTAL) == WorkspaceMode.CRYSTAL
    assert workspace_mode_for_document_kind(DocumentKind.OVERLAY) == WorkspaceMode.OVERLAY_COMPARISON


def test_workspace_policy_for_molecule_read_only_modes() -> None:
    mol = annotate_document_kind(Molecule(name="calc", path="", atoms=[]), DocumentKind.CALCULATION)
    policy = workspace_policy_for_molecule(mol)
    assert policy.mode == WorkspaceMode.CALCULATION_RESULT
    assert policy.read_only is True
    assert policy.enables("calculation")


def test_recommended_first_tab_prefers_visible_tab() -> None:
    policy = workspace_policy(WorkspaceMode.CRYSTAL)
    assert recommended_first_tab(["座標情報", "サマリ", "計算結果"], policy) == 1
    assert recommended_first_tab(["Unknown"], policy) == 0


def test_workspace_manager_does_not_change_current_tab_on_selection_refresh() -> None:
    from molecule_editor.gui.workspace_manager import WorkspaceManagerMixin

    class DummyStatusBar:
        def __init__(self) -> None:
            self.messages = []

        def showMessage(self, text: str, timeout: int = 0) -> None:
            self.messages.append((text, timeout))

    class DummyTabs:
        def __init__(self) -> None:
            self.current_index = 2
            self.set_calls = []

        def count(self) -> int:
            return 4

        def tabText(self, index: int) -> str:
            return ["分子表示", "座標情報", "サマリ", "計算結果"][index]

        def setCurrentIndex(self, index: int) -> None:
            self.current_index = index
            self.set_calls.append(index)

    class DummyView:
        molecule = annotate_document_kind(Molecule(name="calc", path="", atoms=[]), DocumentKind.CALCULATION)

    class DummyWindow(WorkspaceManagerMixin):
        def __init__(self) -> None:
            self.view = DummyView()
            self.tabs = DummyTabs()
            self._status = DummyStatusBar()
            self._current_workspace_mode = ""

        def statusBar(self) -> DummyStatusBar:
            return self._status

    win = DummyWindow()
    win._apply_workspace_for_current_molecule()
    assert win.tabs.current_index == 2
    assert win.tabs.set_calls == []
    assert win._current_workspace_mode == WorkspaceMode.CALCULATION_RESULT.value
