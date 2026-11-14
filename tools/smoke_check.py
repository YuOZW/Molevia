from __future__ import annotations

import compileall
import sys
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# The execution environment used for source checks may not have heavy GUI/VTK
# dependencies installed.  The document-capability smoke test only needs type
# placeholders, so provide a tiny stub before importing core.models.
try:
    import vtkmodules.all  # type: ignore  # noqa: F401
except Exception:  # pragma: no cover - only used in minimal CI/source-check envs
    import types

    vtk_pkg = types.ModuleType("vtkmodules")
    vtk_all = types.ModuleType("vtkmodules.all")
    vtk_all.vtkImageData = object
    sys.modules.setdefault("vtkmodules", vtk_pkg)
    sys.modules.setdefault("vtkmodules.all", vtk_all)

from molecule_editor.core.documents import (  # noqa: E402
    CrystalDocument,
    DocumentKind,
    MoleculeDocument,
    annotate_document_kind,
    capabilities_for_molecule,
    make_document,
)
from molecule_editor.core.models import Atom, Molecule  # noqa: E402


def check_compile() -> None:
    ok = compileall.compile_dir(str(ROOT / "molecule_editor"), quiet=1)
    if not ok:
        raise SystemExit("compileall failed")


def check_document_capabilities() -> None:
    mol = annotate_document_kind(Molecule("m", "", [Atom("C", 0, 0, 0)]))
    caps = capabilities_for_molecule(mol)
    assert caps.kind == DocumentKind.MOLECULE
    assert caps.geometry_editable
    crystal = annotate_document_kind(
        Molecule("c", "", [Atom("C", 0, 0, 0)], source_format="cif", metadata={"crystal_view": True}),
        DocumentKind.CRYSTAL,
    )
    caps = capabilities_for_molecule(crystal)
    assert caps.kind == DocumentKind.CRYSTAL
    assert caps.crystal_tools_enabled
    assert not caps.geometry_editable

    doc = make_document(mol)
    assert isinstance(doc, MoleculeDocument)
    assert doc.capabilities.geometry_editable

    crystal_doc = make_document(crystal)
    assert isinstance(crystal_doc, CrystalDocument)
    assert crystal_doc.capabilities.crystal_tools_enabled


def check_overlay_document() -> None:
    from molecule_editor.core.models import Bond
    from molecule_editor.core.overlay import create_overlay_molecule, overlay_rmsd_table, parse_correspondence_text

    a = Molecule("a", "", [Atom("C", 0, 0, 0), Atom("H", 1, 0, 0), Atom("H", 0, 1, 0)], [Bond(0, 1), Bond(0, 2)])
    b = Molecule("b", "", [Atom("C", 1, 1, 1), Atom("H", 2, 1, 1), Atom("H", 1, 2, 1)], [Bond(0, 1), Bond(0, 2)])
    overlay, results = create_overlay_molecule([a, b], align_to_first=True)
    caps = capabilities_for_molecule(overlay)
    assert caps.kind == DocumentKind.OVERLAY
    assert caps.overlay_tools_enabled
    assert not caps.geometry_editable
    assert len(overlay.atoms) == 6
    assert len(results) == 1
    assert "RMSD" in overlay_rmsd_table(overlay)
    ref, mob = parse_correspondence_text("1-3", "1 2 3", 3, 3)
    assert ref == [0, 1, 2] and mob == [0, 1, 2]


def check_stage10_exports() -> None:
    from molecule_editor.core.models import Bond
    from molecule_editor.core.ux_exports import (
        atoms_csv_text,
        bonds_csv_text,
        molecule_report_text,
        selected_measurements_csv_text,
        shortcuts_text,
        user_manual_text,
    )

    mol = Molecule("water", "", [Atom("O", 0, 0, 0), Atom("H", 0.96, 0, 0), Atom("H", -0.24, 0.93, 0)], [Bond(0, 1), Bond(0, 2)])
    assert "Molevia report" in molecule_report_text(mol)
    assert "index,element" in atoms_csv_text(mol)
    assert "atom_i,atom_j" in bonds_csv_text(mol)
    assert "distance" in selected_measurements_csv_text(mol, [0, 1])
    assert "Ctrl+O" in shortcuts_text()
    assert "# Molevia ユーザーマニュアル" in user_manual_text()


def check_cif_reader() -> None:
    cif_text = """data_smoke
_cell_length_a 10
_cell_length_b 10
_cell_length_c 10
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_space_group_name_H-M_alt 'P 1'
loop_
_space_group_symop_id
_space_group_symop_operation_xyz
1 x,y,z
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
C1 C 0.10 0.10 0.10
C2 C 0.24 0.10 0.10
loop_
_geom_bond_atom_site_label_1
_geom_bond_atom_site_label_2
_geom_bond_distance
C1 C2 1.40
"""
    from molecule_editor.crystal.cif_reader import read_cif_crystals

    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "smoke.cif"
        path.write_text(cif_text, encoding="utf-8")
        crystals = read_cif_crystals(str(path))
    assert len(crystals) == 1
    assert len(crystals[0].sites_asym) == 2
    assert len(crystals[0].geom_bonds) == 1
    assert crystals[0].metadata.get("cif_loader") in {"gemmi", "fallback"}


if __name__ == "__main__":
    check_compile()
    check_document_capabilities()
    check_overlay_document()
    check_stage10_exports()
    check_cif_reader()
    print("smoke check passed")
