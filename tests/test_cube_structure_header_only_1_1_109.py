from __future__ import annotations

from molecule_editor.core.cube_fast import read_cube_header


def test_read_cube_header_does_not_require_scalar_payload(tmp_path) -> None:
    cube_path = tmp_path / "header_only.cube"
    cube_path.write_text(
        "Header only\n"
        "No scalars needed for header parse\n"
        "   -2 1.000000 2.000000 3.000000\n"
        "    4 0.250000 0.000000 0.000000\n"
        "    5 0.000000 0.300000 0.000000\n"
        "    6 0.000000 0.000000 0.350000\n"
        "    6 6.000000 1.000000 2.000000 3.000000\n"
        "    1 1.000000 1.100000 2.100000 3.100000\n",
        encoding="utf-8",
    )

    header = read_cube_header(cube_path)

    assert header.title == "Header only"
    assert header.n_atoms_raw == -2
    assert header.n_atoms == 2
    assert header.expected_value_count == 4 * 5 * 6
    assert header.origin == (1.0, 2.0, 3.0)
    assert header.dimensions == (4, 5, 6)
    assert header.axes == ((0.25, 0.0, 0.0), (0.0, 0.3, 0.0), (0.0, 0.0, 0.35))
    assert [atom.atomic_number for atom in header.atoms] == [6, 1]
