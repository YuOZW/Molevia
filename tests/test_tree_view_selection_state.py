from __future__ import annotations

import pytest

from tests.qt_test_utils import make_qt_app

from molecule_editor.core.documents import annotate_document_kind
from molecule_editor.core.models import Atom, Molecule


@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _mol(name: str, *, kind: str = "molecule") -> Molecule:
    mol = Molecule(
        name=name,
        path="",
        atoms=[Atom("C", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 1.0)],
        bonds=[],
        source_format="cif" if kind == "crystal" else "xyz",
    )
    annotate_document_kind(mol, kind)
    if kind == "crystal":
        mol.metadata["crystal_view"] = True
        mol.metadata["cif_data_block_name"] = name
    return mol


def test_tree_switch_restores_per_structure_camera_projection(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol_a = _mol("A")
        mol_b = _mol("B")
        win._add_molecule(mol_a, activate=True)
        win._set_camera_projection_mode("Orthographic")
        assert mol_a.metadata["camera_projection_mode"] == "Orthographic"

        win._add_molecule(mol_b, activate=True)
        assert win.view.molecule is mol_b
        assert win.view.camera_projection_mode == "Perspective"

        win.tree.setCurrentItem(win._mol_tree_items[id(mol_a)])
        assert win.view.molecule is mol_a
        assert win.view.camera_projection_mode == "Orthographic"

        win.tree.setCurrentItem(win._mol_tree_items[id(mol_b)])
        assert win.view.molecule is mol_b
        assert win.view.camera_projection_mode == "Perspective"
    finally:
        win.close()


def test_top_level_file_group_item_switches_to_representative_structure(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol_a = _mol("frame-a")
        mol_b = _mol("frame-b")
        win._add_file_group("multi.xyz", [mol_a, mol_b], activate=True)
        root = win.tree.topLevelItem(0)
        child_a = root.child(0)
        child_b = root.child(1)

        assert win.view.molecule is mol_b
        win.tree.setCurrentItem(child_a)
        assert win.view.molecule is mol_a

        win.tree.setCurrentItem(root)
        assert win.view.molecule is mol_b
        assert root.data(0, 0) is not None  # Qt.UserRole holds a displayable molecule index.

        win.tree.setCurrentItem(child_b)
        assert win.view.molecule is mol_b
    finally:
        win.close()


def test_multi_cif_child_tree_names_stay_stable_after_view_mutation(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        mol_a = _mol("block_a", kind="crystal")
        mol_b = _mol("block_b", kind="crystal")
        win._add_file_group("multi.cif", [mol_a, mol_b], activate=True)
        root = win.tree.topLevelItem(0)
        child_a = root.child(0)
        child_b = root.child(1)
        original_a = child_a.text(0)
        original_b = child_b.text(0)

        win.tree.setCurrentItem(child_a)
        mol_a.metadata["crystal_display_mode"] = "packing_2x2x2"
        win._refresh_after_crystal_view_mutation(mol_a, "")
        assert child_a.text(0) == original_a
        assert child_b.text(0) == original_b

        win.tree.setCurrentItem(child_b)
        mol_b.metadata["crystal_color_by_molecule"] = True
        win._refresh_after_crystal_view_mutation(mol_b, "")
        assert child_a.text(0) == original_a
        assert child_b.text(0) == original_b
    finally:
        win.close()


def test_tree_scope_and_camera_policy_controls_are_between_tree_and_toolbox(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        assert win.left_vertical_splitter.widget(0) is win.tree
        assert win.left_vertical_splitter.widget(1) is win.structure_scope_widget
        assert win.left_vertical_splitter.widget(2) is win.view_camera_policy_widget
        assert win.left_vertical_splitter.widget(3) is win.tool_scroll
        labels = [win.view_camera_policy_combo.itemText(i) for i in range(win.view_camera_policy_combo.count())]
        assert "ファイルごとに保存" in labels
        assert "全ファイルでズーム共通" in labels
        assert "切替時にデフォルトへ戻す" in labels
    finally:
        win.close()


def test_tree_switch_per_file_policy_restores_camera_state(qt_app) -> None:
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        idx = win.view_camera_policy_combo.findData("per_file")
        assert idx >= 0
        win.view_camera_policy_combo.setCurrentIndex(idx)
        mol_a = _mol("A")
        mol_b = _mol("B")
        win._add_molecule(mol_a, activate=True)
        win._add_molecule(mol_b, activate=True)

        item_a = win._mol_tree_items[id(mol_a)]
        item_b = win._mol_tree_items[id(mol_b)]
        win.tree.setCurrentItem(item_a)
        state_a = {
            "position": (11.0, 12.0, 13.0),
            "focal_point": (1.0, 2.0, 3.0),
            "view_up": (0.0, 1.0, 0.0),
            "parallel_scale": 2.5,
            "view_angle": 30.0,
            "clipping_range": (0.1, 100.0),
            "parallel_projection": False,
        }
        assert win.view.restore_camera_state(state_a, render=False)
        win.tree.setCurrentItem(item_b)
        win.tree.setCurrentItem(item_a)

        restored = win.view.camera_state()
        assert restored is not None
        assert tuple(round(v, 6) for v in restored["position"]) == state_a["position"]
        assert tuple(round(v, 6) for v in restored["focal_point"]) == state_a["focal_point"]
        assert round(float(restored["parallel_scale"]), 6) == state_a["parallel_scale"]
    finally:
        win.close()
