from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any


if TYPE_CHECKING:
    from molecule_editor.gui.calculation_browser.animation_controls import AnimationControlsWidget
    from molecule_editor.gui.calculation_browser.results_table import ResultsTableDialog, ResultsTableWidget
    from molecule_editor.gui.calculation_browser.spectrum_panel import SpectrumDialog
    from molecule_editor.gui.calculation_browser.timeline_panel import TimelineDialog

__all__ = [
    "AnimationControlsWidget",
    "ResultsTableDialog",
    "ResultsTableWidget",
    "SpectrumDialog",
    "TimelineDialog",
]

_EXPORT_TO_MODULE = {
    "AnimationControlsWidget": "molecule_editor.gui.calculation_browser.animation_controls",
    "ResultsTableDialog": "molecule_editor.gui.calculation_browser.results_table",
    "ResultsTableWidget": "molecule_editor.gui.calculation_browser.results_table",
    "SpectrumDialog": "molecule_editor.gui.calculation_browser.spectrum_panel",
    "TimelineDialog": "molecule_editor.gui.calculation_browser.timeline_panel",
}


def __getattr__(name: str) -> Any:
    module_name = _EXPORT_TO_MODULE.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = import_module(module_name)
    value = getattr(module, name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
