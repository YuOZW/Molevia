from __future__ import annotations

from pathlib import Path


def _multi_block_cif() -> str:
    block = """data_{name}
_cell_length_a 10
_cell_length_b 10
_cell_length_c 10
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_space_group_name_H-M_alt 'P 1'
_chemical_formula_sum '{formula}'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
C1 C {x} 0.2 0.3
O1 O 0.2 0.2 0.3
"""
    return "\n".join(
        [
            block.format(name="one", formula="C O", x="0.1"),
            block.format(name="two", formula="C O", x="0.2"),
            block.format(name="three", formula="C O", x="0.3"),
        ]
    )


def test_read_cif_all_materializes_only_first_structural_block(tmp_path: Path, monkeypatch) -> None:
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

    mols = read_cif_all(str(path))

    assert calls == ["one"]
    assert len(mols) == 3
    assert mols[0].metadata["cif_lazy_block_resolved"] is True
    assert mols[0].metadata["cif_metadata_first_load"] is True
    assert mols[1].metadata["crystal_lazy_placeholder"] is True
    assert mols[1].metadata["cif_lazy_block_resolved"] is False
    assert mols[1].metadata["cif_data_block_name"] == "two"
    assert mols[1].metadata["cif_data_block_metadata"]["atom_count"] == 2
    assert "crystal_structure" not in mols[1].metadata
    assert "crystal_instances" not in mols[1].metadata


def test_read_cif_block_refs_are_metadata_first(tmp_path: Path) -> None:
    path = tmp_path / "multi.cif"
    path.write_text(_multi_block_cif(), encoding="utf-8")

    from molecule_editor.crystal.cif_reader import read_cif_block_refs

    refs = read_cif_block_refs(str(path))

    assert [ref.data_name for ref in refs] == ["one", "two", "three"]
    assert [ref.metadata["atom_count"] for ref in refs] == [2, 2, 2]
    assert refs[1].metadata["formula_sum"] == "C O"
    assert refs[1].structural is True
    assert refs[1]._crystal is None
