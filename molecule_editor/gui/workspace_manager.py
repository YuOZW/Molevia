from __future__ import annotations

from molecule_editor.core.workspace_modes import workspace_policy_for_molecule


class WorkspaceManagerMixin:
    """Small GUI bridge for Stage 10 workspace switching.

    The mixin intentionally keeps policy decisions in core.workspace_modes so
    tests can exercise the behavior without constructing a QMainWindow.
    """

    def _apply_workspace_for_current_molecule(self) -> None:
        mol = getattr(getattr(self, "view", None), "molecule", None)
        policy = workspace_policy_for_molecule(mol)
        self._current_workspace_mode = policy.mode.value
        # Do not switch the visible tab here.  This method is called whenever
        # the tree selection changes, so changing tabs from the workspace policy
        # makes the UI jump back to サマリ/計算結果 while the user is browsing
        # structures.  The workspace policy still drives enabled actions and the
        # status hint; explicit user actions or file-open initialization decide
        # the selected tab.
        status = getattr(self, "statusBar", None)
        if callable(status):
            status().showMessage(policy.status_hint, 2500)
