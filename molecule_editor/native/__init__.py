from __future__ import annotations

"""Optional native acceleration entry points for Molevia.

The GUI and pure-Python code must keep working when the native extension is not
built.  This module centralizes loading, diagnostics, environment switches, and
lightweight call counters so users can tell whether the C++ path is actually in
use.
"""

from dataclasses import asdict, dataclass, field
from functools import lru_cache
import importlib
import os
from types import ModuleType
from typing import Any

_DISABLE_ENV = "MOLEVIA_DISABLE_NATIVE"
_REQUIRE_ENV = "MOLEVIA_REQUIRE_NATIVE"


@dataclass(frozen=True)
class NativeStatus:
    available: bool
    disabled: bool = False
    required: bool = False
    module_name: str = "molecule_editor._molevia_native"
    module_path: str | None = None
    import_error: str | None = None
    info: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _env_flag(name: str) -> bool:
    value = os.environ.get(name, "")
    return value.strip().lower() in {"1", "true", "yes", "on"}


@lru_cache(maxsize=1)
def _load_native() -> tuple[ModuleType | None, str | None]:
    if _env_flag(_DISABLE_ENV):
        return None, f"disabled by {_DISABLE_ENV}=1"
    try:
        return importlib.import_module("molecule_editor._molevia_native"), None
    except Exception as exc:  # pragma: no cover - depends on local build state
        if _env_flag(_REQUIRE_ENV):
            raise RuntimeError(
                "Molevia native extension is required but could not be loaded. "
                "Run `python -m pip install -e . --no-deps` from the project root "
                "or unset MOLEVIA_REQUIRE_NATIVE."
            ) from exc
        return None, f"{type(exc).__name__}: {exc}"


def refresh_native_cache() -> None:
    """Forget cached native-load results.

    Tests and diagnostic tools use this after changing MOLEVIA_* environment
    variables or after compiling the extension in the same Python process.
    """

    _load_native.cache_clear()


def native_module() -> ModuleType | None:
    native, _error = _load_native()
    return native


def is_available() -> bool:
    return native_module() is not None


def startup_status() -> NativeStatus | None:
    """Keep the extension's NumPy initialization off the empty-window path.

    An explicitly required backend must still fail fast. The normal status
    probe runs when the viewport is created or diagnostics are requested.
    """
    if _env_flag(_REQUIRE_ENV) or _env_flag(_DISABLE_ENV):
        return status(refresh=True)
    if _load_native.cache_info().currsize:
        return status()
    return None


def require_native() -> ModuleType:
    native, error = _load_native()
    if native is None:
        raise RuntimeError(error or "Molevia native extension is not available")
    return native


def status(*, refresh: bool = False) -> NativeStatus:
    if refresh:
        refresh_native_cache()
    disabled = _env_flag(_DISABLE_ENV)
    required = _env_flag(_REQUIRE_ENV)
    native, error = _load_native()
    info: dict[str, Any] = {}
    module_path = None
    if native is not None:
        module_path = str(getattr(native, "__file__", "") or "") or None
        try:
            raw_info = native.native_info()
            if isinstance(raw_info, dict):
                info = dict(raw_info)
        except Exception as exc:  # pragma: no cover - defensive diagnostics only
            info = {"native_info_error": f"{type(exc).__name__}: {exc}"}
    return NativeStatus(
        available=native is not None,
        disabled=disabled,
        required=required,
        module_path=module_path,
        import_error=error,
        info=info,
    )



def native_function_available(name: str, *, refresh: bool = False) -> bool:
    """Return True only when the loaded native extension exposes ``name``.

    A user may have an older editable/native build on ``sys.path``.  In that
    case ``status().available`` is true, but newly added kernels are absent.
    Call sites and tests must treat that as a normal Python-fallback case, not
    as proof that the current kernel can be executed.
    """

    if refresh:
        refresh_native_cache()
    native = native_module()
    return native is not None and callable(getattr(native, str(name), None))

def backend_summary(st: NativeStatus | None = None) -> str:
    """Return a compact user-facing backend summary.

    ``available`` means the optional C++ extension was imported successfully.
    When it is not available, accelerated call sites continue with the Python
    implementation unless ``MOLEVIA_REQUIRE_NATIVE`` is set.
    """

    st = status() if st is None else st
    if st.available:
        return "C++ native extension loaded"
    if st.disabled:
        return "Python fallback (native extension disabled)"
    return "Python fallback (native extension unavailable)"



def backend_summary_japanese(st: NativeStatus | None = None) -> str:
    """Return a compact Japanese backend summary."""

    st = status() if st is None else st
    if st.available:
        return "C++拡張を使用中"
    if st.disabled:
        return "Python実装にフォールバック中（C++拡張は環境変数で無効化）"
    return "Python実装にフォールバック中（C++拡張は未読込）"

def backend_status_label(st: NativeStatus | None = None) -> str:
    """Return a short Japanese label suitable for the GUI status bar."""

    st = status() if st is None else st
    if st.available:
        return "C++: 有効"
    if st.disabled:
        return "C++: 無効 / Python"
    return "C++: 未読込 / Python"


def backend_status_tooltip(st: NativeStatus | None = None) -> str:
    """Return a concise tooltip explaining whether native code is active."""

    st = status() if st is None else st
    if st.available:
        path = st.module_path or "unknown path"
        return f"C++ネイティブ拡張を読み込み済みです。\n{path}"
    reason = st.import_error or "native extension unavailable"
    if st.disabled:
        reason = f"disabled by {_DISABLE_ENV}=1"
    return f"C++ネイティブ拡張は使用されていません。Python実装にフォールバック中です。\n理由: {reason}"


def diagnostics_text(*, refresh: bool = False) -> str:
    """Return a Japanese native-acceleration diagnostics report."""

    st = status(refresh=refresh)
    stats = call_stats()
    backend = backend_summary_japanese(st)
    lines = [
        "Molevia C++ / Python バックエンド状態",
        "=" * 42,
        f"使用中のバックエンド: {backend}",
        f"モジュール名: {st.module_name}",
        f"C++拡張の読み込み成功: {st.available}",
        f"C++拡張の無効化指定: {st.disabled}",
        f"C++拡張の必須指定: {st.required}",
    ]
    if st.module_path:
        lines.append(f"モジュールパス: {st.module_path}")
    if st.import_error:
        lines.append(f"import結果/理由: {st.import_error}")
    if st.info:
        functions = st.info.get("functions", [])
        if functions:
            lines.append("C++関数一覧: " + ", ".join(str(x) for x in functions))
        for key in sorted(k for k in st.info if k != "functions"):
            lines.append(f"{key}: {st.info[key]}")
    lines.extend(["", "実行カウンタ", "-" * 16])
    if not stats:
        lines.append("このPythonプロセスでは、まだアクセラレーション対象カーネルは呼び出されていません。")
    else:
        for kernel in sorted(stats):
            counts = stats[kernel]
            lines.append(
                f"{kernel}: C++実行(native)={int(counts.get('native', 0))}, "
                f"Pythonフォールバック(fallback)={int(counts.get('fallback', 0))}, "
                f"C++失敗後フォールバック(error_fallback)={int(counts.get('error_fallback', 0))}, "
                f"純Python実行(python)={int(counts.get('python', 0))}, "
                f"小分子総当たり(python_pairwise)={int(counts.get('python_pairwise', 0))}, "
                f"SciPyフォールバック(scipy_fallback)={int(counts.get('scipy_fallback', 0))}"
            )
    lines.extend([
        "",
        "読み方",
        "-" * 8,
        "C++実行(native) > 0 の場合、そのカーネルは実際にC++拡張で実行されています。",
        "Pythonフォールバック(fallback) > 0 の場合、C++拡張が未読込または無効化されているためPython実装を使っています。",
        "C++失敗後フォールバック(error_fallback) > 0 の場合、C++呼び出しで例外が発生し、MoleviaがPython実装で処理を継続しました。",
        f"比較用にPython実装へ固定するには環境変数 {_DISABLE_ENV}=1 を設定してください。",
        f"C++拡張を必須にして未読込時に失敗させるには環境変数 {_REQUIRE_ENV}=1 を設定してください。",
    ])
    return "\n".join(lines)

_CALL_STATS: dict[str, dict[str, int]] = {}
_DEFAULT_CALL_BACKENDS = {
    "native": 0,
    "python": 0,
    "fallback": 0,
    "error_fallback": 0,
    "python_pairwise": 0,
    "scipy_fallback": 0,
}


def record_native_call(kernel: str, backend: str) -> None:
    counts = _CALL_STATS.setdefault(str(kernel), dict(_DEFAULT_CALL_BACKENDS))
    counts[str(backend)] = int(counts.get(str(backend), 0)) + 1


def reset_call_stats() -> None:
    _CALL_STATS.clear()


def call_stats() -> dict[str, dict[str, int]]:
    return {name: dict(counts) for name, counts in _CALL_STATS.items()}


__all__ = [
    "NativeStatus",
    "backend_status_label",
    "backend_status_tooltip",
    "backend_summary",
    "backend_summary_japanese",
    "call_stats",
    "diagnostics_text",
    "is_available",
    "native_function_available",
    "native_module",
    "record_native_call",
    "refresh_native_cache",
    "require_native",
    "reset_call_stats",
    "startup_status",
    "status",
]
