from __future__ import annotations

import math

from molecule_editor.utils.lazy_import import import_object, lazy_import, require_optional


def test_lazy_import_returns_module() -> None:
    mod = lazy_import("math")
    assert mod.sqrt(9) == 3


def test_import_object_returns_attribute() -> None:
    sqrt = import_object("math", "sqrt")
    assert sqrt(16) == 4


def test_require_optional_error_message() -> None:
    try:
        require_optional("definitely_missing_molevia_optional_module", feature_name="Missing feature")
    except Exception as exc:
        text = str(exc)
        assert "Missing feature" in text
        assert "definitely_missing_molevia_optional_module" in text
    else:  # pragma: no cover
        raise AssertionError("missing optional module did not raise")
