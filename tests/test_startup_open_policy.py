from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from pathlib import Path

import molecule_editor.gui.main_window_file_actions as file_actions_module
from molecule_editor.gui.main_window_file_actions import MainWindowFileActionsMixin


class _LoaderStub:
    def __init__(self) -> None:
        self.started_paths: list[list[str]] = []

    def is_running(self) -> bool:
        return False

    def start(self, paths: list[str]) -> bool:
        self.started_paths.append(list(paths))
        return True


class _Harness(MainWindowFileActionsMixin):
    def __init__(self) -> None:
        self._file_loader = _LoaderStub()
        self.loaded_groups: list[tuple[str, object, bool]] = []
        self.refreshed = False

    def _add_file_group(self, path: str, mols: object, activate: bool = True) -> None:  # noqa: ANN401
        self.loaded_groups.append((path, mols, activate))

    def _refresh_side_texts(self) -> None:
        self.refreshed = True


def test_should_load_paths_async_for_startup_even_single_small_file(tmp_path: Path) -> None:
    path = tmp_path / "small.xyz"
    path.write_text("2\nwater\nO 0 0 0\nH 0 0 1\n", encoding="utf-8")
    harness = _Harness()
    assert harness._should_load_paths_async([str(path)], source="user") is False
    assert harness._should_load_paths_async([str(path)], source="startup") is True


def test_open_paths_uses_async_loader_for_startup_source(monkeypatch, tmp_path: Path) -> None:
    path = tmp_path / "small.xyz"
    path.write_text("2\nwater\nO 0 0 0\nH 0 0 1\n", encoding="utf-8")
    harness = _Harness()

    def _unexpected_sync_read(_path: str) -> object:
        raise AssertionError("startup source should not use synchronous read_structure_documents")

    monkeypatch.setattr(file_actions_module, "read_structure_documents", _unexpected_sync_read)
    harness.open_paths([str(path)], source="startup")
    assert harness._file_loader.started_paths == [[str(path)]]
    assert harness.loaded_groups == []

