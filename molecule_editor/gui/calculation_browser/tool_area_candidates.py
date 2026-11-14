from __future__ import annotations

"""Cached combo/list candidates and lightweight availability probes for tool views.

The visible tool view remains fully expanded.  This module only avoids rebuilding
identical option payloads and rerunning repeated availability probes within the
same tool-view update pass.
"""

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from PySide6 import QtCore, QtWidgets


def _count(owner: object | None, metric: str, amount: int = 1, **metadata: Any) -> None:
    if owner is None:
        return
    try:
        counter = getattr(owner, "_tool_view_count", None)
        if callable(counter):
            counter(metric, amount, **metadata)
    except Exception:
        return


def _event(owner: object | None, name: str, **metadata: Any) -> None:
    if owner is None:
        return
    try:
        emitter = getattr(owner, "_tool_view_event", None)
        if callable(emitter):
            emitter(name, **metadata)
            return
    except Exception:
        return
    try:
        from molecule_editor.gui.calculation_browser.tool_view_profile import tool_view_event

        tool_view_event(name, **metadata)
    except Exception:
        return


def _freeze_hashable(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool, type(None))):
        return value
    if isinstance(value, (tuple, list)):
        return tuple(_freeze_hashable(v) for v in value)
    if isinstance(value, Mapping):
        return tuple(sorted((_freeze_hashable(k), _freeze_hashable(v)) for k, v in value.items()))
    return repr(value)


def combo_options_signature(
    object_name: str,
    values: Iterable[Any],
    labels: Mapping[Any, str],
) -> tuple[Any, ...]:
    values_tuple = tuple(values)
    return (
        str(object_name or ""),
        tuple(_freeze_hashable(value) for value in values_tuple),
        tuple(( _freeze_hashable(value), str(labels.get(value, value)) ) for value in values_tuple),
    )


def cached_combo_options(
    owner: object | None,
    *,
    object_name: str,
    values: Iterable[Any],
    labels: Mapping[Any, str],
) -> tuple[tuple[str, Any], ...]:
    """Return immutable combo options, caching label/data tuples by schema.

    Qt still needs items added when a new QComboBox is created, but the Python
    side no longer rebuilds label/data lists on every full tool-view build.
    """

    values_tuple = tuple(values)
    signature = combo_options_signature(object_name, values_tuple, labels)
    cache = getattr(owner, "_tool_view_combo_option_cache", None) if owner is not None else None
    if not isinstance(cache, dict):
        cache = {}
        try:
            setattr(owner, "_tool_view_combo_option_cache", cache)
        except Exception:
            pass
    cached = cache.get(signature)
    if cached is not None:
        _count(owner, "combo_cache_hit", object_name=object_name, item_count=len(cached))
        _event(owner, "gui.tool_view.combo_cache_hit", object_name=object_name, item_count=len(cached))
        return cached
    options = tuple((str(labels.get(value, value)), value) for value in values_tuple)
    cache[signature] = options
    _count(owner, "combo_cache_miss", object_name=object_name, item_count=len(options))
    _event(owner, "gui.tool_view.combo_cache_miss", object_name=object_name, item_count=len(options))
    return options


def populate_combo_from_options(
    combo: QtWidgets.QComboBox,
    options: Iterable[tuple[str, Any]],
    *,
    owner: object | None = None,
    object_name: str = "",
) -> None:
    options_tuple = tuple(options)
    signature = tuple((label, _freeze_hashable(data)) for label, data in options_tuple)
    try:
        if combo.property("molevia_tool_combo_options_signature") == signature:
            _count(owner, "combo_populate_skipped", object_name=object_name, item_count=len(options_tuple))
            _event(owner, "gui.tool_view.combo_populate_skipped", object_name=object_name, item_count=len(options_tuple))
            return
    except RuntimeError:
        return
    blocker = QtCore.QSignalBlocker(combo)
    try:
        combo.clear()
        for label, data in options_tuple:
            combo.addItem(label, data)
        combo.setProperty("molevia_tool_combo_options_signature", signature)
    finally:
        del blocker
    _count(owner, "combo_rebuild", object_name=object_name, item_count=len(options_tuple))
    _count(owner, "combo_items", len(options_tuple), object_name=object_name)
    _event(owner, "gui.tool_view.combo_populate", object_name=object_name, item_count=len(options_tuple))


def reset_tool_view_availability_cache(owner: object | None) -> None:
    if owner is None:
        return
    try:
        setattr(owner, "_tool_view_availability_cache", {})
    except Exception:
        return


def cached_availability_probe(
    owner: object | None,
    key: Any,
    factory: Callable[[], Any],
    *,
    probe_name: str,
) -> Any:
    cache = getattr(owner, "_tool_view_availability_cache", None) if owner is not None else None
    if not isinstance(cache, dict):
        cache = {}
        try:
            setattr(owner, "_tool_view_availability_cache", cache)
        except Exception:
            pass
    frozen_key = _freeze_hashable(key)
    if frozen_key in cache:
        _count(owner, "availability_cache_hit", probe=probe_name)
        _event(owner, "gui.tool_view.availability_cache_hit", probe=probe_name)
        return cache[frozen_key]
    result = factory()
    cache[frozen_key] = result
    _count(owner, "availability_cache_miss", probe=probe_name)
    _event(owner, "gui.tool_view.availability_cache_miss", probe=probe_name)
    return result


def calculation_availability(owner: object, mol: Any, *, kind: str = "") -> dict[str, Any]:
    """Collect calculation-tool availability once per tool-view update.

    Existing methods are used as-is, so behaviour is preserved.  The result is
    reused within one build pass instead of probing property tables, orbitals,
    dipole vectors, frequencies and trajectory metadata repeatedly.
    """

    key = (
        "calculation",
        id(mol),
        str(kind or ""),
        id(getattr(mol, "metadata", None)),
        len(getattr(mol, "metadata", {}) or {}),
    )

    def build() -> dict[str, Any]:
        metadata = getattr(mol, "metadata", {}) or {}
        trajectory_model = None
        try:
            from molecule_editor.gui.trajectory_viewer import TrajectoryPlaybackModel

            trajectory_model = TrajectoryPlaybackModel.from_molecules(getattr(owner, "molecules", []), mol)
        except Exception:
            trajectory_model = None
        property_tables = []
        try:
            property_tables = list(owner._property_tables_for_current_molecule(mol))
        except Exception:
            property_tables = []
        orbital_records = []
        try:
            orbital_records = list(owner._orbital_records_for_current_molecule(mol))
        except Exception:
            orbital_records = []
        frequencies = []
        try:
            frequencies = list(owner._frequencies_for_current_job(mol))
        except Exception:
            frequencies = []
        td_states = []
        try:
            td_states = list(owner._td_states_for_current_job(mol))
        except Exception:
            td_states = []
        dipole_vector = None
        try:
            dipole_vector = owner._current_dipole_vector(mol)
        except Exception:
            dipole_vector = None
        fchk = metadata.get("fchk") or {}
        return {
            "trajectory_model": trajectory_model,
            "has_trajectory": bool(getattr(trajectory_model, "has_trajectory", False)),
            "property_tables": property_tables,
            "has_property_tables": bool(property_tables),
            "orbital_records": orbital_records,
            "has_orbital_records": bool(orbital_records),
            "frequencies": frequencies,
            "has_frequencies": bool(frequencies),
            "td_states": td_states,
            "has_td_states": bool(td_states),
            "dipole_vector": dipole_vector,
            "has_dipole_vector": dipole_vector is not None,
            "has_charges": bool(
                metadata.get("mulliken_charges")
                or metadata.get("charge_populations")
                or fchk.get("atomic_charges")
                or fchk.get("charge_populations")
                or fchk.get("charge_populations_pending")
            ),
            "has_nmr": bool(metadata.get("nmr_shieldings")),
            "has_cube": getattr(mol, "cube", None) is not None,
        }

    return dict(cached_availability_probe(owner, key, build, probe_name="calculation"))
