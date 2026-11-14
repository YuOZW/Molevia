from __future__ import annotations

from pathlib import Path

import pytest

from molecule_editor.core.frame_topology import LazyFrameMolecule


def _xyz_frame(distance: float, shift: float = 0.0) -> str:
    return (
        "3\n"
        f"distance={distance}\n"
        f"O {shift:.6f} 0.000000 0.000000\n"
        f"H {shift + distance:.6f} 0.000000 0.000000\n"
        f"H {shift - 0.25:.6f} 0.920000 0.000000\n"
    )


def _gaussian_orientation(step: int, distance: float) -> str:
    return f"""
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          8           0        0.000000    0.000000    0.000000
      2          1           0        {distance:0.6f}    0.000000    0.000000
      3          1           0       -0.250000    0.920000    0.000000
 ---------------------------------------------------------------------
 SCF Done:  E(RHF) =  {-75.0-step/100.0: .10f}     A.U. after   8 cycles
"""


def _gaussian_log(distances: list[float]) -> str:
    body = [
        " Entering Gaussian System\n",
        " ----------------------------------------------------------------------\n",
        " #p hf/sto-3g opt\n",
        " ----------------------------------------------------------------------\n",
        " Shared topology optimization\n",
        " ----------------------------------------------------------------------\n",
        " Charge = 0 Multiplicity = 1\n",
    ]
    for step, distance in enumerate(distances, start=1):
        body.append(_gaussian_orientation(step, distance))
    body.append(" Normal termination of Gaussian\n")
    return "".join(body)


def test_multiframe_xyz_reuses_one_topology_and_keeps_later_frames_lazy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "trajectory.xyz"
    path.write_text(_xyz_frame(0.96) + _xyz_frame(0.98, 0.1) + _xyz_frame(0.95, -0.1), encoding="utf-8")

    import molecule_editor.core.bonds as bonds_module

    original = bonds_module.infer_bonds
    calls = 0

    def counted(mol):  # noqa: ANN001, ANN202
        nonlocal calls
        calls += 1
        return original(mol)

    monkeypatch.setattr(bonds_module, "infer_bonds", counted)
    molecules = __import__("molecule_editor.core.molecule_io", fromlist=["read_xyz_all"]).read_xyz_all(str(path))

    assert calls == 1
    assert len(molecules) == 3
    assert not isinstance(molecules[0], LazyFrameMolecule)
    assert all(isinstance(mol, LazyFrameMolecule) for mol in molecules[1:])
    assert all(not mol.is_materialized for mol in molecules[1:])
    assert molecules[1].metadata["shared_frame_topology"] is True
    assert molecules[1].metadata["shared_topology_segment"] == 1
    assert molecules[1].metadata["lazy_frame_storage"] == "coordinate_buffer"

    assert [bond.order for bond in molecules[1].bonds] == [bond.order for bond in molecules[0].bonds]
    assert [atom.symbol for atom in molecules[1].atoms] == ["O", "H", "H"]
    assert molecules[1].is_materialized


def test_xyz_bond_break_starts_a_new_topology_segment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "bond_break.xyz"
    path.write_text(_xyz_frame(0.96) + _xyz_frame(3.50) + _xyz_frame(3.60), encoding="utf-8")

    import molecule_editor.core.bonds as bonds_module

    original = bonds_module.infer_bonds
    calls = 0

    def counted(mol):  # noqa: ANN001, ANN202
        nonlocal calls
        calls += 1
        return original(mol)

    monkeypatch.setattr(bonds_module, "infer_bonds", counted)
    molecules = __import__("molecule_editor.core.molecule_io", fromlist=["read_xyz_all"]).read_xyz_all(str(path))

    assert calls == 2
    assert not isinstance(molecules[1], LazyFrameMolecule)
    assert isinstance(molecules[2], LazyFrameMolecule)
    assert molecules[2].metadata["shared_topology_segment"] == 2
    assert {(bond.i, bond.j) for bond in molecules[1].bonds} == {(0, 2)}
    assert {(bond.i, bond.j) for bond in molecules[2].bonds} == {(0, 2)}


def test_gaussian_stable_frames_share_topology_and_materialize_transparently(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "stable.log"
    path.write_text(_gaussian_log([0.96, 0.98, 0.95, 0.97]), encoding="utf-8")

    import molecule_editor.core.gaussian_log as gaussian_log

    original = gaussian_log._finalize_gaussian_molecule
    calls = 0

    def counted(mol, options=None):  # noqa: ANN001, ANN202
        nonlocal calls
        calls += 1
        return original(mol, options)

    monkeypatch.setattr(gaussian_log, "_finalize_gaussian_molecule", counted)
    molecules = gaussian_log.read_gaussian_log_all(str(path))

    assert calls == 1
    assert len(molecules) == 4
    assert all(isinstance(mol, LazyFrameMolecule) for mol in molecules[1:])
    assert all(not mol.is_materialized for mol in molecules[1:])
    assert [mol.metadata["latest_energy_hartree"] for mol in molecules] == pytest.approx(
        [-75.01, -75.02, -75.03, -75.04]
    )
    assert len(molecules[3].atoms) == 3
    assert len(molecules[3].bonds) == len(molecules[0].bonds)


def test_gaussian_bond_break_disables_sharing_for_changed_frame(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "breaking.log"
    path.write_text(_gaussian_log([0.96, 0.98, 3.50, 3.60]), encoding="utf-8")

    import molecule_editor.core.gaussian_log as gaussian_log

    original = gaussian_log._finalize_gaussian_molecule
    calls = 0

    def counted(mol, options=None):  # noqa: ANN001, ANN202
        nonlocal calls
        calls += 1
        return original(mol, options)

    monkeypatch.setattr(gaussian_log, "_finalize_gaussian_molecule", counted)
    molecules = gaussian_log.read_gaussian_log_all(str(path))

    assert calls == 2
    assert isinstance(molecules[1], LazyFrameMolecule)
    assert not isinstance(molecules[2], LazyFrameMolecule)
    assert isinstance(molecules[3], LazyFrameMolecule)
    assert molecules[3].metadata["shared_topology_segment"] == 2


def test_lazy_frame_deepcopy_and_xyz_export_materialize_safely(tmp_path: Path) -> None:
    from copy import deepcopy

    from molecule_editor.core.molecule_io import write_xyz

    path = tmp_path / "trajectory.xyz"
    path.write_text(_xyz_frame(0.96) + _xyz_frame(0.98), encoding="utf-8")
    molecules = __import__("molecule_editor.core.molecule_io", fromlist=["read_xyz_all"]).read_xyz_all(str(path))
    lazy = molecules[1]
    copied = deepcopy(lazy)

    assert isinstance(copied, LazyFrameMolecule)
    assert not copied.is_materialized
    export_path = tmp_path / "frame2.xyz"
    write_xyz(copied, str(export_path))
    assert copied.atoms[0].symbol == "O"
    assert export_path.read_text(encoding="utf-8").splitlines()[0] == "3"


def test_common_view_center_and_tree_build_do_not_materialize_lazy_frames(tmp_path: Path) -> None:
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from tests.test_tree_summary_lazy_1_1_103 import _DummyWindow
    from molecule_editor.gui.main_window_file_actions import MainWindowFileActionsMixin

    path = tmp_path / "trajectory.xyz"
    path.write_text(_xyz_frame(0.96) + _xyz_frame(0.98, 0.2), encoding="utf-8")
    molecules = __import__("molecule_editor.core.molecule_io", fromlist=["read_xyz_all"]).read_xyz_all(str(path))
    lazy = molecules[1]
    assert isinstance(lazy, LazyFrameMolecule)
    assert not lazy.is_materialized

    center = MainWindowFileActionsMixin._compute_common_view_center(object(), molecules)
    assert center is not None
    assert not lazy.is_materialized

    window = _DummyWindow()
    window._add_file_group(str(path), molecules, activate=False)
    assert not lazy.is_materialized


def test_new_bond_formation_from_initially_distant_pair_starts_new_segment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "bond_form.xyz"
    path.write_text(
        "2\nfar\nH 0 0 0\nH 3.0 0 0\n"
        "2\nformed\nH 0 0 0\nH 0.74 0 0\n",
        encoding="utf-8",
    )
    import molecule_editor.core.bonds as bonds_module

    original = bonds_module.infer_bonds
    calls = 0

    def counted(mol):  # noqa: ANN001, ANN202
        nonlocal calls
        calls += 1
        return original(mol)

    monkeypatch.setattr(bonds_module, "infer_bonds", counted)
    molecules = __import__("molecule_editor.core.molecule_io", fromlist=["read_xyz_all"]).read_xyz_all(str(path))

    assert calls == 2
    assert not isinstance(molecules[1], LazyFrameMolecule)
    assert len(molecules[0].bonds) == 0
    assert len(molecules[1].bonds) == 1


def test_dispatcher_postprocess_preserves_unmaterialized_shared_frames(tmp_path: Path) -> None:
    from molecule_editor.io.file_dispatcher import read_molecules_for_path

    path = tmp_path / "trajectory.xyz"
    path.write_text(_xyz_frame(0.96) + _xyz_frame(0.98), encoding="utf-8")
    molecules = read_molecules_for_path(path)

    assert isinstance(molecules[1], LazyFrameMolecule)
    assert molecules[1].read_only is True
    assert not molecules[1].is_materialized


def test_editable_copy_materializes_lazy_frame_into_plain_molecule(tmp_path: Path) -> None:
    from molecule_editor.core.documents import clone_as_editable_molecule

    path = tmp_path / "trajectory.xyz"
    path.write_text(_xyz_frame(0.96) + _xyz_frame(0.98), encoding="utf-8")
    lazy = __import__("molecule_editor.core.molecule_io", fromlist=["read_xyz_all"]).read_xyz_all(str(path))[1]
    clone = clone_as_editable_molecule(lazy)

    assert isinstance(lazy, LazyFrameMolecule)
    assert not isinstance(clone, LazyFrameMolecule)
    assert clone.read_only is False
    assert len(clone.atoms) == 3
    assert [(bond.i, bond.j, bond.order) for bond in clone.bonds] == [
        (bond.i, bond.j, bond.order) for bond in lazy.bonds
    ]


def test_single_structure_xyz_does_not_build_trajectory_topology(tmp_path: Path) -> None:
    path = tmp_path / "water.xyz"
    path.write_text(_xyz_frame(0.96), encoding="utf-8")
    molecule = __import__("molecule_editor.core.molecule_io", fromlist=["read_xyz_all"]).read_xyz_all(str(path))[0]

    assert not isinstance(molecule, LazyFrameMolecule)
    assert "shared_frame_topology_anchor" not in molecule.metadata
    assert "lazy_frame_storage" not in molecule.metadata
