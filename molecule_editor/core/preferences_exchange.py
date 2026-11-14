from __future__ import annotations

"""Atomic import/export helpers for the Preferences dialog."""

import json
from pathlib import Path
from typing import Any, Mapping

from molecule_editor.core.preferences import MoleviaPreferences, PREFERENCES_EXPORT_FORMAT


class PreferencesImportError(ValueError):
    pass


def export_preferences_document(preferences: MoleviaPreferences) -> dict[str, Any]:
    # MoleviaPreferences intentionally excludes UI history, credentials, recent
    # files and session/structure state, so serializing this schema is safe.
    return {
        "format": PREFERENCES_EXPORT_FORMAT,
        "schema_version": int(preferences.schema_version),
        "preferences": preferences.normalized().to_dict(),
    }


def export_preferences_file(path: str | Path, preferences: MoleviaPreferences) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(export_preferences_document(preferences), ensure_ascii=False, indent=2) + "\n"
    temporary = target.with_name(f".{target.name}.tmp")
    temporary.write_text(payload, encoding="utf-8")
    temporary.replace(target)


def parse_preferences_document(document: Mapping[str, Any]) -> MoleviaPreferences:
    if not isinstance(document, Mapping):
        raise PreferencesImportError("設定ファイルのルートはJSON objectである必要があります。")
    if document.get("format") != PREFERENCES_EXPORT_FORMAT:
        raise PreferencesImportError("Molevia Preferences exportではありません。")
    payload = document.get("preferences")
    if not isinstance(payload, Mapping):
        raise PreferencesImportError("preferences objectがありません。")
    try:
        return MoleviaPreferences.from_dict(dict(payload))
    except Exception as exc:
        raise PreferencesImportError(f"設定内容を読み込めません: {exc}") from exc


def import_preferences_file(path: str | Path) -> MoleviaPreferences:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as exc:
        raise PreferencesImportError(f"設定ファイルを読み込めません: {exc}") from exc
    return parse_preferences_document(data)
