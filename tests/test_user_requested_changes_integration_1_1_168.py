from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.gaussian_log import GaussianLazyList, read_gaussian_log_all
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.core.molecule_io import molecule_to_xyz_text
from molecule_editor.gui.crystal.lazy_dialog_mixins import LazyCrystalDialogMixin
from molecule_editor.gui.workflow_context_menu import (
    EDITABLE_COPY_ACTION_ID,
    EDITABLE_COPY_ACTION_TEXT,
    canonical_workflow_action_id,
    workflow_context_actions_for_molecule,
)
from molecule_editor.rendering.geometry_update import geometry_refresh_signature


def _gaussian_opt_freq_text() -> str:
    return """
 Entering Link 1 = C:\\G16\\l1.exe PID=123
 ----------------------------------------------------------------------
 #p b3lyp/6-31g(d) opt freq
 ----------------------------------------------------------------------
 Long Gaussian title should stay out of XYZ line 2
 ----------------------------------------------------------------------
 Charge = 0 Multiplicity = 1
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          8           0        0.000000    0.000000    0.000000
      2          1           0        0.957200    0.000000    0.000000
      3          1           0       -0.239600    0.926600    0.000000
 ---------------------------------------------------------------------
 SCF Done:  E(RB3LYP) =  -4899.3953552600     A.U. after   8 cycles
 Frequencies --    100.0000   200.0000   300.0000
 Red. masses --      1.0000     1.1000     1.2000
 Frc consts  --      0.5000     0.6000     0.7000
 IR Inten    --     10.0000    20.0000    30.0000
 Atom  AN      X      Y      Z        X      Y      Z        X      Y      Z
   1   8     0.1    0.0    0.0      0.0    0.1    0.0      0.0    0.0    0.1
   2   1    -0.1    0.0    0.0      0.0   -0.1    0.0      0.0    0.0   -0.1
   3   1     0.0    0.0    0.0      0.0    0.0    0.0      0.0    0.0    0.0
 Frequencies --    400.0000   500.0000   600.0000
 Red. masses --      1.3000     1.4000     1.5000
 Frc consts  --      0.8000     0.9000     1.0000
 IR Inten    --     40.0000    50.0000    60.0000
 Atom  AN      X      Y      Z        X      Y      Z        X      Y      Z
   1   8     0.2    0.0    0.0      0.0    0.2    0.0      0.0    0.0    0.2
   2   1    -0.2    0.0    0.0      0.0   -0.2    0.0      0.0    0.0   -0.2
   3   1     0.0    0.0    0.0      0.0    0.0    0.0      0.0    0.0    0.0
 Normal termination of Gaussian
""".lstrip()


def _mol(
    name: str,
    *,
    path: str | None = None,
    source_format: str = "xyz",
    read_only: bool = False,
    metadata: dict | None = None,
) -> Molecule:
    return Molecule(
        name=name,
        path=path or name,
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.2, 0.0, 0.0)],
        bonds=[Bond(0, 1, 1)],
        source_format=source_format,
        read_only=read_only,
        metadata=dict(metadata or {}),
    )


def test_requested_gaussian_preview_and_coordinate_title_contract(tmp_path: Path) -> None:
    path = tmp_path / "opt_freq.log"
    path.write_text(_gaussian_opt_freq_text(), encoding="utf-8")

    mol = read_gaussian_log_all(str(path))[0]

    assert mol.metadata["coordinate_title"] == "Opt.1: E=-4899.3953552600"
    assert molecule_to_xyz_text(mol).splitlines()[1] == "Opt.1: E=-4899.3953552600"
    assert isinstance(mol.metadata["frequencies"], GaussianLazyList)
    assert mol.metadata["frequencies"].is_resolved is False
    assert [mode["index"] for mode in mol.metadata["frequency_preview_modes"]] == [1, 2, 3]
    assert [mode["frequency"] for mode in mol.metadata["frequency_preview_modes"]] == pytest.approx([100.0, 200.0, 300.0])
    assert mol.metadata["frequency_preview_truncated"] is True
    assert mol.metadata["frequencies"].is_resolved is False


def test_requested_tree_context_copy_contract_is_single_canonical_action() -> None:
    mols = [
        annotate_document_kind(_mol("calc.log", source_format="gaussian_log", read_only=True), DocumentKind.CALCULATION),
        annotate_document_kind(_mol("crystal.cif", source_format="cif", read_only=True), DocumentKind.CRYSTAL),
        _mol("input.gjf", source_format="gaussian_input"),
        _mol("frames.xyz", read_only=True, metadata={"multi_structure_document": True, "frame_count": 3}),
    ]

    for mol in mols:
        copy_actions = [
            action
            for action in workflow_context_actions_for_molecule(mol)
            if canonical_workflow_action_id(action.action_id) == EDITABLE_COPY_ACTION_ID
        ]
        assert len(copy_actions) == 1
        assert copy_actions[0].action_id == EDITABLE_COPY_ACTION_ID
        assert copy_actions[0].text == EDITABLE_COPY_ACTION_TEXT


class _Renderer:
    def __init__(self) -> None:
        self.removed: list[object] = []

    def RemoveActor(self, actor: object) -> None:  # noqa: N802 - VTK-compatible spelling
        self.removed.append(actor)


def test_requested_force_overlay_contract_clears_when_molecule_identity_changes() -> None:
    from molecule_editor.gui.molecule_view import VTKMoleculeView

    old = _mol("force.log", source_format="gaussian_log", metadata={"forces_hartree_per_bohr": [(0.1, 0.0, 0.0), (0.0, 0.2, 0.0)]})
    fchk = _mol("density.fchk", source_format="fchk")
    view = VTKMoleculeView.__new__(VTKMoleculeView)
    view.molecule = old
    view.selected_atoms = [0]
    view.display_mode = "Ball-and-stick"
    view.color_mode = "Default"
    view.style_mode = "Default"
    view.bond_order_display_mode = "Single"
    view.atom_label_mode = "none"
    view.outline_emphasis_enabled = False
    view.crystal_ellipsoid_visible = False
    view.force_arrows_visible = True
    view.force_vectors = [(0.1, 0.0, 0.0), (0.0, 0.2, 0.0)]
    view.force_arrow_actor = object()
    view.dipole_arrow_visible = False
    view.dipole_vector = None
    view.dipole_arrow_actor = None
    view.renderer = _Renderer()
    view._geometry_refresh_signature = geometry_refresh_signature(
        old,
        display_mode=view.display_mode,
        color_mode=view.color_mode,
        style_mode=view.style_mode,
        bond_order_display_mode=view.bond_order_display_mode,
        atom_label_mode=view.atom_label_mode,
        outline_emphasis_enabled=view.outline_emphasis_enabled,
        crystal_ellipsoid_visible=view.crystal_ellipsoid_visible,
        force_arrows_visible=True,
        dipole_arrow_visible=False,
    )
    calls: list[str] = []
    view.set_camera_projection_mode = lambda mode, *, render=True: calls.append("projection")
    view.refresh_geometry_only = lambda *, render=True, source="": calls.append("geometry") or True
    view.refresh_scene = lambda reset_camera=False: calls.append("full")
    view._sync_scene_layers = lambda: calls.append("sync_layers")
    view._render = lambda: calls.append("render")
    view._emit_selection_changed_with_reason = lambda reason, *, previous_selection_count=0: calls.append("selection")

    VTKMoleculeView.set_molecule(view, fchk, reset_camera=False)

    assert view.force_vectors is None
    assert view.force_arrows_visible is False
    assert view.force_arrow_actor is None
    assert calls.count("full") == 1
    assert "geometry" not in calls


class _StatusBar:
    def __init__(self) -> None:
        self.messages: list[tuple[str, int]] = []

    def showMessage(self, message: str, timeout: int = 0) -> None:  # Qt-compatible name
        self.messages.append((message, int(timeout)))


class _CrystalDialogHost(LazyCrystalDialogMixin):
    def __init__(self) -> None:
        self.view = SimpleNamespace(
            molecule=Molecule(
                name="diagnostic.cif",
                path="diagnostic.cif",
                atoms=[],
                source_format="cif",
                metadata={
                    "cif_diagnostics_report": {
                        "name": "diagnostic.cif",
                        "diagnostics": [{"severity": "warning", "code": "cif.test", "message": "synthetic"}],
                        "diagnostic_count": 1,
                    }
                },
            )
        )
        self._status_bar = _StatusBar()

    def _is_crystal_molecule(self, mol: Molecule | None = None) -> bool:
        return True

    def statusBar(self) -> _StatusBar:  # Qt-compatible name
        return self._status_bar


def test_requested_cif_diagnostics_contract_uses_existing_lazy_dialog_forwarder() -> None:
    host = _CrystalDialogHost()

    host.show_crystal_read_warnings()

    assert host._status_bar.messages
    assert "CIF診断" in host._status_bar.messages[-1][0]
