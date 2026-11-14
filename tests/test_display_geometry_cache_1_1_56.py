from __future__ import annotations

import numpy as np
import pytest

from tests.qt_test_utils import make_qt_app

from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.packing import build_display_molecule
from molecule_editor.settings import DisplayGeometryCacheKey


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _identity() -> SymmetryOperation:
    return SymmetryOperation(0, np.eye(3), np.zeros(3), "x,y,z")


def _inversion() -> SymmetryOperation:
    return SymmetryOperation(1, -np.eye(3), np.zeros(3), "-x,-y,-z")


def _crystal_molecule():
    crystal = CrystalStructure(
        name="cache-crystal",
        path="",
        cell=UnitCell.from_parameters(10.0, 10.0, 10.0, 90.0, 90.0, 90.0),
        sites_asym=[CrystalSite("C1", "C", np.asarray([0.10, 0.20, 0.30], dtype=float))],
        symmetry_ops=[_identity(), _inversion()],
    )
    return build_display_molecule(crystal, "asymmetric")


def _set_combo_data(combo, value: str) -> None:  # noqa: ANN001
    idx = combo.findData(value)
    assert idx >= 0
    combo.setCurrentIndex(idx)


def test_display_geometry_cache_key_excludes_visual_settings() -> None:
    mol = _crystal_molecule()
    crystal_values = {
        "crystal.display_mode": "asu_symmetry_packing_2x2x2",
        "crystal.packing_range": ((0, 2), (0, 2), (0, 2)),
        "crystal.raw_asu_symmetry_expansion": True,
        "crystal.molecule_preserving_packing": False,
    }
    key1 = DisplayGeometryCacheKey.from_crystal_settings(mol, {**crystal_values, "visual.color_mode": "Default"})
    key2 = DisplayGeometryCacheKey.from_crystal_settings(mol, {**crystal_values, "visual.color_mode": "Monochrome"})
    assert key1 == key2


def test_crystal_display_reuses_cached_geometry_when_returning_to_same_mode(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _crystal_molecule()
        win._add_molecule(mol, activate=True)
        combo = win.tool_area_widget.findChild(type(win._tool_crystal_display_combo), "crystal_display_mode_combo")
        assert combo is not None

        _set_combo_data(combo, "asu_symmetry_packing_2x2x2")
        first_store_count = win.display_geometry_cache.stores
        first_hit_count = win.display_geometry_cache.hits
        assert first_store_count >= 1
        assert mol.metadata.get("display_geometry_cache_hit") is False

        _set_combo_data(combo, "asymmetric")
        _set_combo_data(combo, "asu_symmetry_packing_2x2x2")

        assert win.display_geometry_cache.hits > first_hit_count
        assert mol.metadata.get("display_geometry_cache_hit") is True
        assert mol.metadata["crystal_display_mode"] == "asu_symmetry_packing_2x2x2"
    finally:
        win.close()


def test_visual_material_change_does_not_clear_display_geometry_cache(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol = _crystal_molecule()
        win._add_molecule(mol, activate=True)
        crystal_combo = win.tool_area_widget.findChild(type(win._tool_crystal_display_combo), "crystal_display_mode_combo")
        assert crystal_combo is not None

        _set_combo_data(crystal_combo, "asu_symmetry_packing_2x2x2")
        cache_size = len(win.display_geometry_cache)
        store_count = win.display_geometry_cache.stores

        win._set_color_mode("Monochrome")

        assert len(win.display_geometry_cache) == cache_size
        assert win.display_geometry_cache.stores == store_count
        assert "crystal_geometry" not in set(mol.metadata.get("settings_dirty_categories") or [])
    finally:
        win.close()
