from __future__ import annotations

from pathlib import Path


def _tiny_cif() -> str:
    return """
data_one
_cell_length_a 5
_cell_length_b 5
_cell_length_c 5
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
C1 C 0 0 0

""".strip()


def test_lazy_cif_resolution_preserves_requested_color_mode(tmp_path: Path, monkeypatch) -> None:
    from molecule_editor.core.models import Atom, Molecule
    from molecule_editor.crystal import cif_lazy_display
    from molecule_editor.crystal.cif_lazy_display import (
        build_lazy_cif_block_placeholder,
        clear_lazy_cif_block_display_cache_for_tests,
        resolve_lazy_cif_block_molecule,
    )
    from molecule_editor.crystal.cif_reader import read_cif_block_refs

    clear_lazy_cif_block_display_cache_for_tests()
    path = tmp_path / "one.cif"
    path.write_text(_tiny_cif(), encoding="utf-8")
    ref = read_cif_block_refs(str(path))[0]
    seen: list[bool] = []

    def fake_build_initial_display(crystal, *, color_by_molecule=False):  # noqa: ANN001, ANN202
        seen.append(bool(color_by_molecule))
        return Molecule(
            name="resolved",
            path=str(path),
            atoms=[Atom("C", 0.0, 0.0, 0.0)],
            bonds=[],
            source_format="cif",
            read_only=True,
            metadata={"crystal_structure": crystal, "crystal_color_by_molecule": bool(color_by_molecule)},
        )

    monkeypatch.setattr(cif_lazy_display, "build_initial_cif_display_molecule", fake_build_initial_display)
    placeholder = build_lazy_cif_block_placeholder(ref, color_by_molecule=True)
    resolve_lazy_cif_block_molecule(placeholder)

    assert seen == [True]
    assert placeholder.metadata["crystal_color_by_molecule"] is True


def test_initial_cif_display_uses_requested_color_mode(tmp_path: Path) -> None:
    from molecule_editor.core.document_options import DocumentLoadOptions
    from molecule_editor.core.molecule_io import read_cif_all

    path = tmp_path / "initial.cif"
    path.write_text(_tiny_cif(), encoding="utf-8")
    mol = read_cif_all(str(path), DocumentLoadOptions(cif_color_by_molecule=True))[0]
    assert mol.metadata["crystal_color_by_molecule"] is True
