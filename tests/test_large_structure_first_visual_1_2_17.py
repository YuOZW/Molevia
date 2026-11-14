from __future__ import annotations

from molecule_editor.core.bond_order_inference import (
    BOND_ORDER_INFERENCE_PENDING_KEY,
    apply_auto_bond_order_inference_if_needed,
    should_defer_bond_order_inference,
)
from molecule_editor.core.edit_history import make_snapshot, restore_snapshot_data
from molecule_editor.core.geometry_stats import (
    get_molecule_geometry_stats,
    geometry_revision,
)
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.rendering.large_scene_lod import large_scene_lod_policy, large_scene_lod_policy_for_counts


def _mol(atom_count: int, bond_count: int, *, source_format: str = "xyz") -> Molecule:
    atoms = [Atom("C", float(i), 0.0, 0.0) for i in range(atom_count)]
    bonds = [Bond(i, i + 1, 1) for i in range(min(bond_count, max(0, atom_count - 1)))]
    return Molecule(name="m", path="m.xyz", atoms=atoms, bonds=bonds, source_format=source_format)


def test_generic_huge_molecule_uses_preview_lod_without_changing_small_or_packing_contract() -> None:
    generic = large_scene_lod_policy_for_counts(
        atom_count=50_000,
        bond_count=50_000,
        crystal_display_mode="",
        display_mode="Ball-and-stick",
        bond_order_display_mode="Explicit",
        outline_emphasis_enabled=True,
    )
    assert generic.enabled is True
    assert generic.level == "huge"
    assert generic.reason == "large_generic_structure"
    assert generic.display_mode_override == "Line"
    assert generic.bond_order_display_mode == "Single"
    assert generic.outline_emphasis_enabled is False
    assert generic.build_interactive_bond_actor is False
    assert generic.build_labels is False

    small = large_scene_lod_policy_for_counts(
        atom_count=100,
        bond_count=100,
        crystal_display_mode="",
        display_mode="Ball-and-stick",
        bond_order_display_mode="Explicit",
        outline_emphasis_enabled=True,
    )
    assert small.enabled is False

    packing = large_scene_lod_policy_for_counts(
        atom_count=50_000,
        bond_count=50_000,
        crystal_display_mode="packing_2x2x2",
        display_mode="Ball-and-stick",
        bond_order_display_mode="Explicit",
        outline_emphasis_enabled=True,
    )
    assert packing.enabled is True
    assert packing.reason == "large_crystal_packing_scene"
    assert packing.display_mode_override is None




def test_full_quality_override_disables_preview_without_changing_saved_preferences() -> None:
    mol = _mol(10_000, 9_999)
    mol.metadata["_molevia_large_scene_full_quality"] = True
    policy = large_scene_lod_policy(
        mol,
        display_mode="Ball-and-stick",
        bond_order_display_mode="Explicit",
        outline_emphasis_enabled=True,
    )
    assert policy.enabled is False
    assert policy.reason == "full_quality_requested"
    assert policy.bond_order_display_mode == "Explicit"
    assert policy.outline_emphasis_enabled is True

def test_geometry_stats_are_reused_and_snapshot_restore_invalidates_cache() -> None:
    mol = _mol(3, 2)
    first = get_molecule_geometry_stats(mol)
    second = get_molecule_geometry_stats(mol)
    assert first is second
    before_revision = geometry_revision(mol)

    snap = make_snapshot(mol)
    mol.atoms[0].x = 99.0
    restore_snapshot_data(mol, snap)

    assert geometry_revision(mol) > before_revision
    third = get_molecule_geometry_stats(mol)
    assert third is not first
    assert third.positions[0, 0] == 0.0


def test_large_distance_connectivity_defers_bond_order_inference() -> None:
    mol = _mol(10_000, 9_999)
    mol.metadata["bond_connectivity_source"] = "distance"
    mol.metadata["explicit_bond_orders"] = False

    assert should_defer_bond_order_inference(mol, mode="conservative") is True
    report = apply_auto_bond_order_inference_if_needed(mol, mode="conservative")
    assert report is None
    assert mol.metadata[BOND_ORDER_INFERENCE_PENDING_KEY] is True
    assert "bond_order_inference" not in mol.metadata


def test_explicit_bonds_and_small_molecules_are_not_deferred() -> None:
    small = _mol(20, 19)
    small.metadata["bond_connectivity_source"] = "distance"
    assert should_defer_bond_order_inference(small, mode="conservative") is False

    explicit = _mol(10_000, 9_999)
    explicit.metadata["explicit_bond_orders"] = True
    assert should_defer_bond_order_inference(explicit, mode="conservative") is False


def test_background_enrichment_result_uses_document_and_revision_guards() -> None:
    from PySide6 import QtCore
    from molecule_editor.core.geometry_stats import mark_molecule_geometry_changed
    from molecule_editor.gui.bond_order_enrichment import (
        BondOrderEnrichmentManager,
        BondOrderEnrichmentResult,
    )

    app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])

    class Window:
        pass

    mol = _mol(3, 2)
    mol.metadata[BOND_ORDER_INFERENCE_PENDING_KEY] = True
    window = Window()
    window.molecules = [mol]
    manager = BondOrderEnrichmentManager(window)
    result = BondOrderEnrichmentResult(
        molecule_id=id(mol),
        revision=geometry_revision(mol),
        bond_count=2,
        orders=(2, 1),
        summary={"method": "distance_valence_v1", "mode": "conservative", "changed_count": 1},
        details=(),
    )
    manager._apply_result(result)
    assert [bond.order for bond in mol.bonds] == [2, 1]
    assert mol.metadata[BOND_ORDER_INFERENCE_PENDING_KEY] is False
    assert mol.metadata["bond_order_inference_background_done"] is True

    mol2 = _mol(3, 2)
    mol2.metadata[BOND_ORDER_INFERENCE_PENDING_KEY] = True
    window.molecules = [mol2]
    stale = BondOrderEnrichmentResult(
        molecule_id=id(mol2),
        revision=geometry_revision(mol2),
        bond_count=2,
        orders=(2, 2),
        summary={"changed_count": 2},
        details=(),
    )
    mark_molecule_geometry_changed(mol2)
    manager._apply_result(stale)
    assert [bond.order for bond in mol2.bonds] == [1, 1]
    assert mol2.metadata["bond_order_inference_background_discarded"] == "geometry_revision_changed"

    del app


def test_background_enrichment_propagates_orders_to_shared_lazy_frames() -> None:
    from PySide6 import QtCore
    from molecule_editor.core.frame_topology import SharedFrameTopology, lazy_frame_from_atoms
    from molecule_editor.gui.bond_order_enrichment import BondOrderEnrichmentManager, BondOrderEnrichmentResult

    app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
    anchor = _mol(3, 2)
    anchor.path = "trajectory.xyz"
    anchor.metadata.update({
        BOND_ORDER_INFERENCE_PENDING_KEY: True,
        "shared_topology_segment": 1,
        "shared_frame_topology_anchor": True,
        "job_index": 1,
    })
    topology = SharedFrameTopology.from_molecule(anchor, segment=1)
    frame_source = _mol(3, 0)
    frame_source.path = anchor.path
    frame_source.metadata["job_index"] = 1
    lazy = lazy_frame_from_atoms(frame_source, topology)
    other_job_source = _mol(3, 0)
    other_job_source.path = anchor.path
    other_job_source.metadata["job_index"] = 2
    other_job = lazy_frame_from_atoms(other_job_source, topology)

    class Window:
        pass

    window = Window()
    window.molecules = [anchor, lazy, other_job]
    manager = BondOrderEnrichmentManager(window)
    manager._apply_result(
        BondOrderEnrichmentResult(
            molecule_id=id(anchor),
            revision=geometry_revision(anchor),
            bond_count=2,
            orders=(2, 1),
            summary={"changed_count": 1},
            details=(),
        )
    )

    assert lazy.is_materialized is False
    assert [bond.order for bond in lazy.bonds] == [2, 1]
    assert [bond.order for bond in other_job.bonds] == [1, 1]
    assert anchor.metadata["bond_order_inference_shared_frame_count"] == 1
    del app


def test_background_enrichment_refreshes_an_already_requested_full_quality_view() -> None:
    from PySide6 import QtCore
    from molecule_editor.gui.bond_order_enrichment import BondOrderEnrichmentManager, BondOrderEnrichmentResult

    app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
    mol = _mol(3, 2)
    mol.metadata[BOND_ORDER_INFERENCE_PENDING_KEY] = True
    mol.metadata["_molevia_large_scene_full_quality"] = True

    class View:
        molecule = mol

        def __init__(self) -> None:
            self.refresh_calls: list[bool] = []

        def refresh_scene(self, *, reset_camera: bool) -> None:
            self.refresh_calls.append(bool(reset_camera))

    class Window:
        pass

    window = Window()
    window.molecules = [mol]
    window.view = View()
    manager = BondOrderEnrichmentManager(window)
    manager._apply_result(
        BondOrderEnrichmentResult(
            molecule_id=id(mol),
            revision=geometry_revision(mol),
            bond_count=2,
            orders=(2, 1),
            summary={"changed_count": 1},
            details=(),
        )
    )

    assert window.view.refresh_calls == [False]
    del app


def test_deferred_enrichment_runs_after_event_loop_turn() -> None:
    from PySide6 import QtCore
    from molecule_editor.gui.bond_order_enrichment import BondOrderEnrichmentManager

    app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])

    class Window(QtCore.QObject):
        def __init__(self, molecule: Molecule) -> None:
            super().__init__()
            self.molecules = [molecule]

    mol = Molecule(
        name="co",
        path="co.xyz",
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom("O", 1.22, 0.0, 0.0)],
        bonds=[Bond(0, 1, 1)],
        source_format="xyz",
        metadata={
            BOND_ORDER_INFERENCE_PENDING_KEY: True,
            "bond_connectivity_source": "distance",
            "explicit_bond_orders": False,
        },
    )
    window = Window(mol)
    manager = BondOrderEnrichmentManager(window)
    assert manager.schedule_after_first_visual(mol, delay_ms=0) is True
    assert mol.metadata.get("bond_order_inference_background_done") is not True

    loop = QtCore.QEventLoop()
    timer = QtCore.QTimer()
    timer.setInterval(10)

    def poll() -> None:
        if mol.metadata.get("bond_order_inference_background_done") or mol.metadata.get("bond_order_inference_background_error"):
            loop.quit()

    timer.timeout.connect(poll)
    timer.start()
    QtCore.QTimer.singleShot(3000, loop.quit)
    loop.exec()
    timer.stop()

    assert mol.metadata.get("bond_order_inference_background_done") is True
    assert mol.metadata[BOND_ORDER_INFERENCE_PENDING_KEY] is False
    assert mol.bonds[0].order == 2
    del app
