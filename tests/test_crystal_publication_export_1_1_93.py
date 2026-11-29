from __future__ import annotations

from pathlib import Path

import pytest

from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.crystal.models import CrystalSite, CrystalStructure, SymmetryOperation, UnitCell
from molecule_editor.crystal.publication_export import (
    CrystalFigureExportSettings,
    apply_publication_export_settings_to_molecule,
    build_publication_crystal_figure_plan,
    build_publication_crystal_svg,
    export_publication_crystal_png,
    load_publication_export_settings,
    restore_publication_export_settings,
    save_publication_export_settings,
)


def _crystal_molecule() -> Molecule:
    cell = UnitCell.from_parameters(6.0, 7.0, 8.0, 90.0, 100.0, 90.0)
    crystal = CrystalStructure(
        name="pub_crystal",
        path="pub.cif",
        cell=cell,
        sites_asym=[
            CrystalSite("C1", "C", cell.cart_to_fractional([0.0, 0.0, 0.0])),
            CrystalSite("O1", "O", cell.cart_to_fractional([1.2, 0.0, 0.0])),
        ],
        symmetry_ops=[SymmetryOperation(1, __import__("numpy").eye(3), __import__("numpy").zeros(3), "x,y,z")],
    )
    mol = Molecule(
        "publication crystal",
        "pub.cif",
        [Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.2, 0.0, 0.0)],
        [Bond(0, 1)],
        source_format="cif",
    )
    mol.metadata.update(
        {
            "crystal_view": True,
            "crystal_structure": crystal,
            "crystal_unit_cell": cell.as_metadata(),
            "crystal_last_interactions": [
                {"type": "H-bond", "atom1_index": 0, "atom2_index": 1, "distance": 2.7, "angle": 172.0, "symmetry_code": "x,y,z"}
            ],
        }
    )
    return mol


class _FakeView:
    def __init__(self) -> None:
        self.calls: list[tuple[str, bool, int]] = []

    def save_png(self, path: str, *, transparent: bool = False, scale: int = 1) -> None:
        self.calls.append((path, transparent, scale))
        Path(path).write_bytes(b"fake png")


def test_publication_crystal_png_export_helper_uses_transparent_high_resolution_options(tmp_path: Path) -> None:
    mol = _crystal_molecule()
    view = _FakeView()
    settings = CrystalFigureExportSettings(
        scale=5,
        transparent_background=True,
        view_axis="b",
        cell_frame_style="thin_black",
        contact_label_style="distance_angle_symmetry",
        atom_label_style="element_index",
        ellipsoid_style="translucent",
        packing_diagram_preset="packing_3x3x3",
    )

    plan = export_publication_crystal_png(view, mol, tmp_path / "figure.png", settings)

    assert (tmp_path / "figure.png").read_bytes() == b"fake png"
    assert view.calls == [(str(tmp_path / "figure.png"), True, 5)]
    assert plan.transparent_background is True
    assert plan.scale == 5
    assert plan.view_axis == "b"
    assert plan.file_format == "png"
    assert plan.view_axis_plan is not None


def test_publication_export_settings_are_applied_and_restored() -> None:
    mol = _crystal_molecule()
    mol.metadata["crystal_cell_frame_style"] = "original"
    settings = CrystalFigureExportSettings(
        cell_frame_style="publication_box",
        contact_label_style="compact",
        atom_label_style="none",
        ellipsoid_style="wireframe",
        packing_diagram_preset="unit_cell",
    )

    restore = apply_publication_export_settings_to_molecule(mol, settings)

    assert mol.metadata["crystal_cell_frame_style"] == "publication_box"
    assert mol.metadata["crystal_contact_label_style"] == "compact"
    assert mol.metadata["crystal_atom_label_style"] == "none"
    assert mol.metadata["crystal_ellipsoid_style"] == "wireframe"
    assert mol.metadata["crystal_packing_diagram_preset"] == "unit_cell"

    restore_publication_export_settings(mol, restore)
    assert mol.metadata["crystal_cell_frame_style"] == "original"
    assert "crystal_contact_label_style" not in mol.metadata


def test_publication_export_settings_roundtrip_and_svg_preview(tmp_path: Path) -> None:
    mol = _crystal_molecule()
    settings = CrystalFigureExportSettings(
        width=2400,
        height=1800,
        transparent_background=True,
        view_axis="c",
        atom_label_style="element",
        contact_label_style="distance",
    )
    path = tmp_path / "settings.json"
    save_publication_export_settings(settings, path)
    loaded = load_publication_export_settings(path)
    assert loaded.width == 2400
    assert loaded.height == 1800
    assert loaded.transparent_background is True

    plan = build_publication_crystal_figure_plan(mol, tmp_path / "figure.svg", loaded)
    svg = build_publication_crystal_svg(plan)
    assert "<svg" in svg
    assert "Molevia" in svg
    assert "view axis: c" in svg
    assert "contact labels: distance" in svg


def test_physical_dimensions_include_margins_and_persist_settings(tmp_path: Path) -> None:
    settings = CrystalFigureExportSettings(width_mm=88, height_mm=66, dpi=600, margin_mm=3, font_size_pt=8)
    assert settings.pixel_dimensions() == (2079, 1559)
    plan = build_publication_crystal_figure_plan(_crystal_molecule(), tmp_path / "figure.png", settings)
    assert (plan.width, plan.height, plan.dpi, plan.margin_mm) == (2079, 1559, 600, 3)
    save_publication_export_settings(settings, tmp_path / "settings.json")
    loaded = load_publication_export_settings(tmp_path / "settings.json")
    assert loaded.pixel_dimensions() == settings.pixel_dimensions()
    assert CrystalFigureExportSettings(width_mm=88).pixel_dimensions(aspect=2.0) == (2079, 1040)
    with pytest.raises(ValueError, match="finite and positive"):
        CrystalFigureExportSettings(width_mm=float("nan")).clipped()
    with pytest.raises(ValueError, match="pixel dimensions"):
        CrystalFigureExportSettings(width_mm=1000).pixel_dimensions()
