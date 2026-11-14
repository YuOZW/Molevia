from __future__ import annotations

from typing import Optional

from molecule_editor.config.constants import VIEW_CAMERA_POLICY_MODES
from molecule_editor.core.models import Molecule
from molecule_editor.settings import SettingsWriteTarget


class MainWindowCameraPolicyMixin:
    def _view_camera_policy(self) -> str:
        combo = getattr(self, "view_camera_policy_combo", None)
        value = combo.currentData() if combo is not None else self.preferences.visual.view_camera_policy
        value = str(value or "per_file")
        return value if value in VIEW_CAMERA_POLICY_MODES else "per_file"

    def _on_view_camera_policy_changed(self, _index: int = -1) -> None:
        policy = self._view_camera_policy()
        if self.preferences.visual.view_camera_policy != policy:
            writer = getattr(self, "settings_writer", None)
            if writer is not None:
                writer.write("camera.view_policy", policy, target=SettingsWriteTarget.PERSISTENT, save_persistent=True)
                self.preferences = writer.preferences
                from molecule_editor.config.preferences_store import app_settings_from_preferences
                self.app_settings = app_settings_from_preferences(self.preferences)
        self._store_view_camera_state_for_current_molecule()
        labels = {
            "per_file": "ファイルごとに視点を保存します",
            "shared_zoom": "ズームを全ファイルで共有します",
            "reset": "切替時に視点をデフォルトへ戻します",
        }
        self.statusBar().showMessage(labels.get(policy, "視点切替設定を変更しました"), 3000)

    def _view_camera_key_for_molecule(self, mol: Molecule) -> str:
        return self._view_center_key_for_molecule(mol)

    def _camera_state_for_key(self, key: str) -> Optional[dict]:
        if not key:
            return None
        for mol in self.molecules:
            if self._view_camera_key_for_molecule(mol) == key:
                state = mol.metadata.get("view_camera_state")
                if isinstance(state, dict):
                    return state
        return None

    def _store_camera_state_for_key(self, key: str, state: object) -> None:
        if not key or not isinstance(state, dict):
            return
        for mol in self.molecules:
            if self._view_camera_key_for_molecule(mol) == key:
                mol.metadata["view_camera_state"] = dict(state)

    def _store_view_camera_state_for_current_molecule(self) -> None:
        mol = getattr(self.view, "molecule", None)
        if mol is None or not hasattr(self.view, "camera_state"):
            return
        try:
            state = self.view.camera_state()
        except Exception:
            return
        if not isinstance(state, dict):
            return
        policy = self._view_camera_policy()
        if policy == "shared_zoom":
            self._shared_view_camera_state = dict(state)
        elif policy == "per_file":
            self._store_camera_state_for_key(self._view_camera_key_for_molecule(mol), state)

    def _restore_camera_state_after_tree_switch(self, mol: Molecule, *, render: bool = True) -> bool:
        if not hasattr(self.view, "restore_camera_state"):
            return False
        policy = self._view_camera_policy()
        state = None
        if policy == "per_file":
            state = self._camera_state_for_key(self._view_camera_key_for_molecule(mol))
        elif policy == "shared_zoom":
            state = self._shared_view_camera_state
        if not isinstance(state, dict):
            return False
        try:
            return bool(self.view.restore_camera_state(state, render=render))
        except Exception:
            return False
