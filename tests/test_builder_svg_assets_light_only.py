from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "molecule_editor"
BUILDER_ASSETS = PACKAGE / "assets" / "builder"
ICONS = PACKAGE / "assets" / "icons"


def _assert_svg(path: Path) -> None:
    assert path.exists(), path
    assert path.suffix == ".svg"
    text = path.read_text(encoding="utf-8")
    assert "<svg" in text
    assert "</svg>" in text
    assert "href=\"http://" not in text
    assert "href=\"https://" not in text


def test_structure_builder_configs_use_only_supplied_svg_assets() -> None:
    builder = json.loads((PACKAGE / "builder_elements.json").read_text(encoding="utf-8"))
    groups = json.loads((PACKAGE / "functional_groups.json").read_text(encoding="utf-8"))

    references = [item["image"] for item in builder["geometry_templates"]]
    references += [item["image"] for item in groups["groups"]]

    assert len(references) == 43
    assert all(reference.endswith(".svg") for reference in references)
    assert all("assets/builder/" in reference for reference in references)
    for reference in references:
        _assert_svg(PACKAGE / reference)


def test_structure_builder_has_no_png_assets_or_png_references() -> None:
    assert not list(BUILDER_ASSETS.glob("*.png"))
    assert len(list(BUILDER_ASSETS.glob("*.svg"))) == 43
    text = (PACKAGE / "builder_elements.json").read_text(encoding="utf-8")
    text += (PACKAGE / "functional_groups.json").read_text(encoding="utf-8")
    assert ".png" not in text


def test_dark_icon_assets_are_removed() -> None:
    assert not (ICONS / "dark").exists()
    assert not (PACKAGE / "assets" / "molevia_icon_dark_noframe.ico").exists()


def test_icon_catalog_and_registry_are_light_only() -> None:
    catalog = json.loads((ICONS / "catalog.json").read_text(encoding="utf-8"))
    assert catalog
    assert all("dark" not in entry for entry in catalog)
    assert all(str(entry.get("light", "")).startswith("molecule_editor/assets/icons/light/") for entry in catalog)


def test_all_builder_svgs_render_as_qicons() -> None:
    import pytest
    pytest.importorskip("PySide6")
    from PySide6 import QtCore, QtGui, QtWidgets

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    assert app is not None
    for path in sorted(BUILDER_ASSETS.glob("*.svg")):
        icon = QtGui.QIcon(str(path))
        assert not icon.isNull(), path
        pixmap = icon.pixmap(QtCore.QSize(132, 88))
        assert not pixmap.isNull(), path
        assert pixmap.width() > 0 and pixmap.height() > 0


def test_molevia_palette_is_fixed_light() -> None:
    import pytest
    pytest.importorskip("PySide6")
    from PySide6 import QtGui, QtWidgets
    from molecule_editor.gui.theme import apply_light_application_palette, should_use_dark_icon

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    apply_light_application_palette(app)
    window = app.palette().color(QtGui.QPalette.ColorRole.Window)
    base = app.palette().color(QtGui.QPalette.ColorRole.Base)
    text = app.palette().color(QtGui.QPalette.ColorRole.Text)
    assert window.lightness() >= 128
    assert base.lightness() >= 128
    assert text.lightness() < 128
    assert should_use_dark_icon(app) is False


def test_beta_1_2_29_release_notes_document_icon_migration() -> None:
    notes = ROOT / "docs" / "releases" / "1.2" / "1.2.29.md"
    assert notes.is_file()
    note_text = notes.read_text(encoding="utf-8")
    assert "Fixed light appearance" in note_text
    assert "43 SVG assets" in note_text
