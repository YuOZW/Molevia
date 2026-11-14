from molecule_editor.crystal.cif_reader import parse_cif_symmetry_code


def test_parse_cif_symmetry_code():
    parsed = parse_cif_symmetry_code("2_565")
    assert parsed == (1, (0, 1, 0))
    assert parse_cif_symmetry_code(".") is None
