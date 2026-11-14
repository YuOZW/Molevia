from __future__ import annotations

import os

import numpy as np
import pytest

from molecule_editor.crystal.models import CrystalSite, CrystalStructure, UnitCell
from molecule_editor.crystal.symmetry import parse_symmetry_operations
from molecule_editor.crystal.symmetry_images import _generate_asu_images_native, generate_asu_images
from molecule_editor.native import native_function_available, refresh_native_cache
from molecule_editor.native.crystal_symmetry import expand_asu_images_native


def _sample_crystal() -> CrystalStructure:
    cell = UnitCell.from_parameters(10.0, 10.0, 10.0, 90.0, 90.0, 90.0)
    sites = [
        CrystalSite("C1", "C", np.array([0.95, 0.10, 0.10], dtype=np.float64)),
        CrystalSite("C2", "C", np.array([0.05, 0.10, 0.10], dtype=np.float64)),
        CrystalSite("O1", "O", np.array([0.20, 0.70, 0.20], dtype=np.float64)),
    ]
    return CrystalStructure(
        "sample",
        "",
        cell,
        sites,
        parse_symmetry_operations(["x,y,z", "-x,-y,-z"]),
    )


def _image_signature(images):
    return [
        (
            image.symop_index,
            image.display_shift,
            [inst.site_index for inst in image.instances],
            [tuple(int(v) for v in inst.cell_shift) for inst in image.instances],
            np.round(np.asarray([inst.frac for inst in image.instances], dtype=np.float64), 8).tolist(),
        )
        for image in images
    ]


def test_native_kernel_registry_includes_crystal_symmetry() -> None:
    from molecule_editor.native.kernels import NATIVE_KERNEL_GROUPS

    assert NATIVE_KERNEL_GROUPS["crystal_symmetry"] == ("expand_asu_images",)


def test_expand_asu_images_native_disabled_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOLEVIA_DISABLE_NATIVE", "1")
    refresh_native_cache()
    try:
        crystal = _sample_crystal()
        result = expand_asu_images_native(
            np.asarray([site.frac for site in crystal.sites_asym], dtype=np.float64),
            np.asarray([op.rotation for op in crystal.symmetry_ops], dtype=np.float64),
            np.asarray([op.translation for op in crystal.symmetry_ops], dtype=np.float64),
            ((0, 1), (0, 1), (0, 1)),
            crystal.cell.frac_to_cart,
            np.asarray([0.76, 0.76, 0.66], dtype=np.float64),
            np.asarray([0, 0, 0], dtype=np.int64),
            np.asarray([1, 1, 2], dtype=np.int64),
        )
        assert result is None
    finally:
        monkeypatch.delenv("MOLEVIA_DISABLE_NATIVE", raising=False)
        refresh_native_cache()


def test_native_asu_image_expansion_matches_python_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    if not native_function_available("expand_asu_images", refresh=True):
        pytest.skip("native expand_asu_images kernel is not built")
    crystal = _sample_crystal()
    ranges = ((0, 2), (0, 1), (0, 1))

    native_images = _generate_asu_images_native(crystal, ranges, deduplicate=True)
    assert native_images is not None

    monkeypatch.setenv("MOLEVIA_DISABLE_NATIVE", "1")
    refresh_native_cache()
    try:
        python_images = generate_asu_images(crystal, ranges, deduplicate=True)
    finally:
        monkeypatch.delenv("MOLEVIA_DISABLE_NATIVE", raising=False)
        refresh_native_cache()

    assert _image_signature(native_images) == _image_signature(python_images)


def test_generate_asu_images_uses_native_when_available() -> None:
    if not native_function_available("expand_asu_images", refresh=True):
        pytest.skip("native expand_asu_images kernel is not built")
    crystal = _sample_crystal()
    images = generate_asu_images(crystal, ((0, 1), (0, 1), (0, 1)))
    assert images
    assert any(inst.symop_index == 1 for image in images for inst in image.instances)
