from __future__ import annotations

import pytest

from molecule_editor.rendering.bonds import _apply_bond_actor_style
from molecule_editor.rendering.styles import apply_atom_material_style


class FakeProperty:
    def __init__(self) -> None:
        self.opacity = 1.0
        self.lighting = True
        self.interpolation = "Phong"
        self.ambient = None
        self.diffuse = None
        self.specular = None
        self.specular_power = None
        self.specular_color = None
        self.color = None
        self.line_width = None

    def SetOpacity(self, value: float) -> None:
        self.opacity = float(value)

    def LightingOn(self) -> None:
        self.lighting = True

    def LightingOff(self) -> None:
        self.lighting = False

    def SetInterpolationToPhong(self) -> None:
        self.interpolation = "Phong"

    def SetInterpolationToFlat(self) -> None:
        self.interpolation = "Flat"

    def SetAmbient(self, value: float) -> None:
        self.ambient = float(value)

    def SetDiffuse(self, value: float) -> None:
        self.diffuse = float(value)

    def SetSpecular(self, value: float) -> None:
        self.specular = float(value)

    def SetSpecularPower(self, value: float) -> None:
        self.specular_power = float(value)

    def SetSpecularColor(self, red: float, green: float, blue: float) -> None:
        self.specular_color = (float(red), float(green), float(blue))

    def SetColor(self, red: float, green: float, blue: float) -> None:
        self.color = (float(red), float(green), float(blue))

    def SetLineWidth(self, value: float) -> None:
        self.line_width = float(value)


class FakeActor:
    def __init__(self) -> None:
        self.force_translucent = False
        self.force_opaque = False

    def ForceTranslucentOn(self) -> None:
        self.force_translucent = True

    def ForceTranslucentOff(self) -> None:
        self.force_translucent = False

    def ForceOpaqueOn(self) -> None:
        self.force_opaque = True

    def ForceOpaqueOff(self) -> None:
        self.force_opaque = False


@pytest.mark.parametrize(
    ("before_style", "after_style"),
    [
        ("Default", "Default"),
        ("Plastic", "Matte"),
        ("Default", "Flat"),
    ],
)
def test_atom_material_leaving_glass_restores_opaque_state(before_style: str, after_style: str) -> None:
    prop = FakeProperty()
    actor = FakeActor()

    apply_atom_material_style(prop, actor, before_style)
    apply_atom_material_style(prop, actor, "Glass")
    assert prop.opacity == pytest.approx(0.42)
    assert actor.force_translucent is True

    apply_atom_material_style(prop, actor, after_style)

    assert prop.opacity == pytest.approx(1.0)
    assert actor.force_translucent is False
    assert actor.force_opaque is False


@pytest.mark.parametrize(
    ("before_style", "after_style"),
    [
        ("Default", "Default"),
        ("Plastic", "Matte"),
        ("Default", "Flat"),
    ],
)
def test_bond_material_leaving_glass_restores_opaque_state(before_style: str, after_style: str) -> None:
    prop = FakeProperty()
    actor = FakeActor()

    _apply_bond_actor_style(actor, prop, "Ball and Stick", "Default", before_style, True)
    _apply_bond_actor_style(actor, prop, "Ball and Stick", "Default", "Glass", True)
    assert prop.opacity == pytest.approx(0.45)
    assert actor.force_translucent is True

    _apply_bond_actor_style(actor, prop, "Ball and Stick", "Default", after_style, True)

    assert prop.opacity == pytest.approx(1.0)
    assert actor.force_translucent is False
    assert actor.force_opaque is False


def test_atom_material_reset_restores_complete_default_baseline_before_overrides() -> None:
    prop = FakeProperty()
    actor = FakeActor()
    actor.force_opaque = True

    apply_atom_material_style(prop, actor, "Glass")
    apply_atom_material_style(prop, actor, "Default")

    assert prop.opacity == pytest.approx(1.0)
    assert prop.lighting is True
    assert prop.interpolation == "Phong"
    assert prop.ambient == pytest.approx(0.10)
    assert prop.diffuse == pytest.approx(0.78)
    assert prop.specular == pytest.approx(0.30)
    assert prop.specular_power == pytest.approx(32.0)
    assert prop.specular_color == (1.0, 1.0, 1.0)
    assert actor.force_translucent is False
    assert actor.force_opaque is False


def test_real_vtk_actors_leave_forced_translucent_pass_after_glass() -> None:
    import molecule_editor.vtk_minimal as vtk

    atom_actor = vtk.vtkActor()
    atom_prop = atom_actor.GetProperty()
    apply_atom_material_style(atom_prop, atom_actor, "Glass")
    assert bool(atom_actor.GetForceTranslucent()) is True
    apply_atom_material_style(atom_prop, atom_actor, "Default")
    assert atom_prop.GetOpacity() == pytest.approx(1.0)
    assert bool(atom_actor.GetForceTranslucent()) is False
    assert bool(atom_actor.GetForceOpaque()) is False

    bond_actor = vtk.vtkActor()
    bond_prop = bond_actor.GetProperty()
    _apply_bond_actor_style(bond_actor, bond_prop, "Ball and Stick", "Default", "Glass", True)
    assert bool(bond_actor.GetForceTranslucent()) is True
    _apply_bond_actor_style(bond_actor, bond_prop, "Ball and Stick", "Default", "Default", True)
    assert bond_prop.GetOpacity() == pytest.approx(1.0)
    assert bool(bond_actor.GetForceTranslucent()) is False
    assert bool(bond_actor.GetForceOpaque()) is False
