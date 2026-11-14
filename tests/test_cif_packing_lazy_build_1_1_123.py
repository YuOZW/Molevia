from __future__ import annotations

import numpy as np

from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell


def _crystal() -> CrystalStructure:
    cell = UnitCell.from_parameters(10, 10, 10, 90, 90, 90)
    return CrystalStructure(
        name="cache",
        path="cache.cif",
        cell=cell,
        sites_asym=[
            CrystalSite("C1", "C", np.array([0.1, 0.2, 0.3], dtype=float)),
            CrystalSite("O1", "O", np.array([0.2, 0.2, 0.3], dtype=float)),
        ],
        symmetry_ops=[SymmetryOperation(1, np.eye(3), np.zeros(3), "x,y,z")],
    )


def test_build_display_molecule_caches_repeated_packing_modes(monkeypatch) -> None:
    import molecule_editor.crystal.display_service as display_service
    from molecule_editor.crystal.packing import build_display_molecule

    crystal = _crystal()
    calls = {"build_crystal_display": 0}
    real_build = display_service.build_crystal_display

    def counted_build(request):  # noqa: ANN001, ANN201
        calls["build_crystal_display"] += 1
        return real_build(request)

    monkeypatch.setattr(display_service, "build_crystal_display", counted_build)

    first = build_display_molecule(crystal, "packing_1x1x1", color_by_molecule=False)
    second = build_display_molecule(crystal, "packing_1x1x1", color_by_molecule=False)

    assert calls["build_crystal_display"] == 1
    assert first is not second
    assert first.atoms is not second.atoms
    assert first.bonds is not second.bonds
    assert first.metadata is not second.metadata
    assert first.metadata["crystal_display_cache_hit"] is False
    assert second.metadata["crystal_display_cache_hit"] is True
    assert second.metadata["crystal_display_cache_key"] == "display:packing_1x1x1:color0"


def test_cache_key_separates_color_by_molecule(monkeypatch) -> None:
    import molecule_editor.crystal.display_service as display_service
    from molecule_editor.crystal.packing import build_display_molecule

    crystal = _crystal()
    calls = {"build_crystal_display": 0}
    real_build = display_service.build_crystal_display

    def counted_build(request):  # noqa: ANN001, ANN201
        calls["build_crystal_display"] += 1
        return real_build(request)

    monkeypatch.setattr(display_service, "build_crystal_display", counted_build)

    mono = build_display_molecule(crystal, "packing_1x1x1", color_by_molecule=False)
    colored = build_display_molecule(crystal, "packing_1x1x1", color_by_molecule=True)
    colored_again = build_display_molecule(crystal, "packing_1x1x1", color_by_molecule=True)

    assert calls["build_crystal_display"] == 2
    assert mono.metadata["crystal_display_cache_key"] == "display:packing_1x1x1:color0"
    assert colored.metadata["crystal_display_cache_key"] == "display:packing_1x1x1:color1"
    assert colored_again.metadata["crystal_display_cache_hit"] is True
