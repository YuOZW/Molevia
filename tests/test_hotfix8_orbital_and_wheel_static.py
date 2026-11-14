from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_exact_fchk_paths_apply_interpolation_before_return() -> None:
    text = (ROOT / "molecule_editor/core/fchk_visualization.py").read_text(encoding="utf-8")
    assert "def _resample_exact_image_if_requested" in text
    mo_start = text.index("def make_fchk_orbital_preview_cube")
    density_start = text.index("def make_molecule_density_preview_cube")
    mo_section = text[mo_start:density_start]
    density_section = text[density_start:]
    assert "_resample_exact_image_if_requested" in mo_section
    assert "_resample_exact_image_if_requested" in density_section
    assert "補完:" in mo_section
    assert "補完:" in density_section


def test_orbital_analysis_has_kind_specific_default_isovalues() -> None:
    text = (ROOT / "molecule_editor/gui/orbital_analysis_dialog.py").read_text(encoding="utf-8")
    defaults_text = (ROOT / "molecule_editor/core/orbital_display_defaults.py").read_text(encoding="utf-8")
    assert "_DEFAULT_ISOVALUE_BY_DATA_KIND" in text
    assert "DEFAULT_MOLECULAR_ORBITAL_ISOVALUE = 0.020" in defaults_text
    assert "RECOMMENDED_ELECTRON_DENSITY_ISOVALUE = 0.001" in defaults_text
    assert "DEFAULT_SPIN_DENSITY_ISOVALUE = 0.005" in defaults_text
    assert "def _on_data_kind_changed" in text
    assert "self.iso_control.valueChanged.connect(self._on_isovalue_changed)" in text


def test_periodic_table_geometry_candidates_use_requested_1_2x_svg_size() -> None:
    from molecule_editor.builder.presentation import (
        PERIODIC_GEOMETRY_ICON_SCALE,
        PERIODIC_GEOMETRY_ICON_SIZE,
    )

    text = (ROOT / "molecule_editor/gui/structure_builder.py").read_text(encoding="utf-8")
    assert PERIODIC_GEOMETRY_ICON_SCALE == 1.2
    assert PERIODIC_GEOMETRY_ICON_SIZE == (106, 71)
    assert "icon_size=PERIODIC_CANDIDATE_ICON_SIZE" in text
    assert "button_size=PERIODIC_CANDIDATE_BUTTON_SIZE" in text


def test_application_installs_global_wheel_guard() -> None:
    app_text = (ROOT / "molecule_editor/app.py").read_text(encoding="utf-8")
    guard_text = (ROOT / "molecule_editor/gui/wheel_guard.py").read_text(encoding="utf-8")
    assert "install_wheel_value_change_guard(app)" in app_text
    assert "QtWidgets.QComboBox" in guard_text
    assert "QtWidgets.QAbstractSpinBox" in guard_text
    assert "QtWidgets.QSlider" in guard_text
    assert "QtCore.QEvent.Type.Wheel" in guard_text
