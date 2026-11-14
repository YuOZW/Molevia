from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from tests.test_structure_builder_ux_tabs import (  # noqa: E402,F401
    test_functional_group_selector_double_click_activates_block,
    test_periodic_geometry_selector_double_click_activates_block,
)
