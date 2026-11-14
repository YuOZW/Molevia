from __future__ import annotations

"""Remote-job panel placeholder used by Stage 11 architecture tests.

Actual SSH/scheduler execution is now connected through the Stage 14 dashboard.  This
stub gives CalculationSetupDialog a stable future extension point without
introducing remote dependencies or storing secrets.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class RemotePanelStubState:
    enabled: bool = False
    profile_name: str = ""
    message: str = "リモートジョブ投入を行う前に実際のリモートプロファイルを読み込んでください。"


def default_remote_panel_state() -> RemotePanelStubState:
    return RemotePanelStubState()
