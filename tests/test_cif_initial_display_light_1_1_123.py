from __future__ import annotations

from pathlib import Path


def _minimal_cif() -> str:
    return """data_one
_cell_length_a 10
_cell_length_b 10
_cell_length_c 10
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_space_group_name_H-M_alt 'P 1'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
C1 C 0.1 0.2 0.3
O1 O 0.2 0.2 0.3
"""


def test_read_cif_all_uses_light_initial_asu_not_full_display_builder(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "one.cif"
    path.write_text(_minimal_cif(), encoding="utf-8")

    import molecule_editor.crystal.display_service as display_service

    calls = {"build_crystal_display": 0}
    real_build = display_service.build_crystal_display

    def counted_build(request):  # noqa: ANN001, ANN201
        calls["build_crystal_display"] += 1
        return real_build(request)

    monkeypatch.setattr(display_service, "build_crystal_display", counted_build)

    from molecule_editor.core.molecule_io import read_cif_all

    mol = read_cif_all(str(path))[0]

    assert calls["build_crystal_display"] == 0
    assert mol.metadata["crystal_display_mode"] == "asymmetric"
    assert mol.metadata["cif_initial_display_light"] is True
    assert mol.metadata["cif_lazy_payload"]["source"] == "alpha_1.1.131"
    assert mol.metadata["crystal_display_cache_key"] == "initial:asymmetric:color0"
    assert mol.metadata["crystal_display_cache_kind"] == "initial_asymmetric"
    assert len(mol.atoms) == 2
    assert len(mol.metadata["crystal_instances"]) == 2
    assert "_crystal_display_molecule_cache_1_1_123" not in mol.metadata["crystal_summary"]["metadata"]


def test_large_initial_cif_defers_bond_perception(tmp_path: Path) -> None:
    rows = []
    for i in range(450):
        frac = (i % 100) / 1000.0
        rows.append(f"C{i + 1} C {frac:.4f} {frac:.4f} {frac:.4f}")
    path = tmp_path / "large.cif"
    path.write_text(
        """data_large
_cell_length_a 50
_cell_length_b 50
_cell_length_c 50
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_space_group_name_H-M_alt 'P 1'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
"""
        + "\n".join(rows)
        + "\n",
        encoding="utf-8",
    )

    from molecule_editor.core.molecule_io import read_cif_all

    mol = read_cif_all(str(path))[0]

    assert mol.metadata["cif_initial_display_light"] is True
    assert mol.metadata["crystal_initial_bonds_deferred"] is True
    assert mol.bonds == []
    assert mol.metadata["crystal_disorder_components_deferred"] is True
