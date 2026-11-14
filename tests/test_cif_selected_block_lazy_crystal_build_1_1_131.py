from __future__ import annotations

from pathlib import Path


def _multi_block_cif() -> str:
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

data_two
_cell_length_a 12
_cell_length_b 12
_cell_length_c 12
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
N1 N 0.1 0.2 0.3
H1 H 0.2 0.2 0.3
"""


def test_lazy_cif_block_materializes_on_selection_and_reuses_cache(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "multi.cif"
    path.write_text(_multi_block_cif(), encoding="utf-8")

    import molecule_editor.crystal.cif_reader as cif_reader

    calls: list[str] = []
    real = cif_reader._crystal_from_parsed

    def counted(path_arg, data_name, scalars, loops, *, loader="fallback"):  # noqa: ANN001, ANN201
        calls.append(str(data_name))
        return real(path_arg, data_name, scalars, loops, loader=loader)

    monkeypatch.setattr(cif_reader, "_crystal_from_parsed", counted)

    from molecule_editor.core.molecule_io import read_cif_all
    from molecule_editor.crystal.cif_lazy_display import resolve_lazy_cif_block_molecule

    mols = read_cif_all(str(path))
    lazy = mols[1]

    assert calls == ["one"]
    assert lazy.atoms == []
    assert lazy.metadata["crystal_lazy_placeholder"] is True

    resolve_lazy_cif_block_molecule(lazy)

    assert calls == ["one", "two"]
    assert lazy.metadata["cif_lazy_block_resolved"] is True
    assert lazy.metadata["crystal_lazy_placeholder"] is False
    assert [atom.symbol for atom in lazy.atoms] == ["N", "H"]
    assert lazy.metadata["crystal_structure"].name == "two"

    resolve_lazy_cif_block_molecule(lazy)

    assert calls == ["one", "two"]


def test_cif_lazy_block_ref_cache_hit_avoids_reparse(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "multi.cif"
    path.write_text(_multi_block_cif(), encoding="utf-8")

    import molecule_editor.crystal.cif_reader as cif_reader

    calls: list[str] = []
    real = cif_reader._crystal_from_parsed

    def counted(path_arg, data_name, scalars, loops, *, loader="fallback"):  # noqa: ANN001, ANN201
        calls.append(str(data_name))
        return real(path_arg, data_name, scalars, loops, loader=loader)

    monkeypatch.setattr(cif_reader, "_crystal_from_parsed", counted)

    from molecule_editor.crystal.cif_reader import read_cif_block_refs

    ref = read_cif_block_refs(str(path))[1]
    first = ref.build_crystal()
    second = ref.build_crystal()

    assert calls == ["two"]
    assert first is second
    assert second.metadata["cif_lazy_block_cache_hit"] is True
