from __future__ import annotations

from functools import lru_cache
from typing import Any


@lru_cache(maxsize=1)
def _load_vtk_module() -> Any:
    import molecule_editor.vtk_minimal as _vtk

    return _vtk


class _LazyVtkProxy:
    def __getattr__(self, name: str) -> Any:
        return getattr(_load_vtk_module(), name)

    def __dir__(self) -> list[str]:
        return sorted(set(super().__dir__()) | set(dir(_load_vtk_module())))


vtk = _LazyVtkProxy()

