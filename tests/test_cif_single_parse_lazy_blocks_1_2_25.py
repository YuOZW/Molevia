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
_chemical_formula_sum 'C O'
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
_chemical_formula_sum 'C H'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
LAZY_SENTINEL C 0.1 0.2 0.3
H1 H 0.2 0.2 0.3

data_metadata_only
_audit_creation_method 'metadata only'
"""


def test_read_cif_block_refs_calls_gemmi_read_file_once(tmp_path: Path, monkeypatch) -> None:
    import gemmi

    path = tmp_path / "multi.cif"
    path.write_text(_multi_block_cif(), encoding="utf-8")

    calls: list[str] = []
    real = gemmi.cif.read_file

    def counted(path_arg):  # noqa: ANN001, ANN202
        calls.append(str(path_arg))
        return real(path_arg)

    monkeypatch.setattr(gemmi.cif, "read_file", counted)

    from molecule_editor.crystal.cif_reader import read_cif_block_refs

    refs = read_cif_block_refs(str(path))

    assert [ref.data_name for ref in refs] == ["one", "two", "metadata_only"]
    assert calls == [str(path)]
    assert all(ref.loader == "gemmi" for ref in refs)


def test_nonselected_gemmi_block_payload_stays_lazy_until_materialized(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "multi.cif"
    path.write_text(_multi_block_cif(), encoding="utf-8")

    import molecule_editor.crystal.cif_reader as cif_reader

    converted_values: list[str] = []
    real = cif_reader._gemmi_value_to_str

    def tracked(value):  # noqa: ANN001, ANN202
        converted = real(value)
        converted_values.append(converted)
        return converted

    monkeypatch.setattr(cif_reader, "_gemmi_value_to_str", tracked)

    from molecule_editor.core.molecule_io import read_cif_all
    from molecule_editor.crystal.cif_lazy_display import resolve_lazy_cif_block_molecule

    mols = read_cif_all(str(path))

    assert len(mols) == 2
    assert mols[0].metadata["cif_lazy_block_resolved"] is True
    assert mols[1].metadata["crystal_lazy_placeholder"] is True
    assert "LAZY_SENTINEL" not in converted_values

    ref = mols[1].metadata["cif_lazy_block_ref"]
    assert ref.payload_materialized is False
    assert ref.scalars is None
    assert ref.loops is None

    resolve_lazy_cif_block_molecule(mols[1])

    assert "LAZY_SENTINEL" in converted_values
    assert ref.payload_materialized is True
    assert ref.scalars is not None
    assert ref.loops is not None
    assert [atom.symbol for atom in mols[1].atoms] == ["C", "H"]


def test_parse_cif_blocks_compatibility_uses_single_gemmi_document(tmp_path: Path, monkeypatch) -> None:
    import gemmi

    path = tmp_path / "multi.cif"
    path.write_text(_multi_block_cif(), encoding="utf-8")

    calls = 0
    real = gemmi.cif.read_file

    def counted(path_arg):  # noqa: ANN001, ANN202
        nonlocal calls
        calls += 1
        return real(path_arg)

    monkeypatch.setattr(gemmi.cif, "read_file", counted)

    from molecule_editor.crystal.cif_reader import parse_cif_blocks

    parsed = parse_cif_blocks(str(path))

    assert calls == 1
    assert [name for name, _scalars, _loops in parsed] == ["one", "two", "metadata_only"]
    assert parsed[1][1]["_chemical_formula_sum"] == "C H"


def test_gemmi_failure_falls_back_without_detection_reparse(tmp_path: Path, monkeypatch) -> None:
    import gemmi

    path = tmp_path / "fallback.cif"
    path.write_text(_multi_block_cif(), encoding="utf-8")

    calls = 0

    def fail_once(_path_arg):  # noqa: ANN001, ANN202
        nonlocal calls
        calls += 1
        raise RuntimeError("synthetic gemmi parse failure")

    monkeypatch.setattr(gemmi.cif, "read_file", fail_once)

    from molecule_editor.crystal.cif_reader import read_cif_block_refs

    refs = read_cif_block_refs(str(path))

    assert calls == 1
    assert [ref.data_name for ref in refs] == ["one", "two", "metadata_only"]
    assert all(ref.loader == "fallback" for ref in refs)
    assert refs[1].payload_materialized is True


def test_startup_suite_exports_gemmi_read_call_count() -> None:
    from tools.profile_startup_suite import extract_run_metrics

    metrics = extract_run_metrics(
        {
            "startup_trace": {
                "span_summary": {
                    "cif.gemmi_read_file": {"count": 1, "total_seconds": 0.125},
                }
            }
        }
    )

    assert metrics["cif_gemmi_read_file_count"] == 1
    assert metrics["cif_gemmi_read_file_seconds"] == 0.125
