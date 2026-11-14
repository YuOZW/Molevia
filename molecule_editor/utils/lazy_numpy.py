from __future__ import annotations

from typing import Any, Optional

_NUMPY_MODULE: Optional[Any] = None


def _load_numpy() -> Any:
    global _NUMPY_MODULE
    if _NUMPY_MODULE is None:
        import numpy as _numpy

        _NUMPY_MODULE = _numpy
    return _NUMPY_MODULE


class _LazyNumpyProxy:
    def __getattr__(self, name: str) -> Any:
        return getattr(_load_numpy(), name)

    def __dir__(self) -> list[str]:
        return sorted(set(super().__dir__()) | set(dir(_load_numpy())))


np = _LazyNumpyProxy()

