from __future__ import annotations

from hashlib import sha256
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


def test_cif_lazy_policy_defers_only_tree_keyrepeat_not_final_commit() -> None:
    from molecule_editor.core.ux_responsiveness import ux_input_begin
    from molecule_editor.crystal.cif_lazy_display import should_defer_lazy_cif_block_resolution

    burst = ux_input_begin(
        "tree_navigation",
        input_name="KeyRepeat",
        input_category="continuous",
        input_subtype="tree_key_repeat_burst",
        burst_id="tree_burst_test",
    )
    final = ux_input_begin(
        "tree_navigation_final_commit",
        input_name="FinalSelection",
        input_category="commit_after_burst",
        input_subtype="tree_key_release_final_commit",
        burst_id="tree_burst_test",
    )
    mouse = ux_input_begin("tree_mouse_selection", input_name="MouseClick", input_category="discrete")

    assert should_defer_lazy_cif_block_resolution(burst) is True
    assert should_defer_lazy_cif_block_resolution(final) is False
    assert should_defer_lazy_cif_block_resolution(mouse) is False
    assert should_defer_lazy_cif_block_resolution(None) is False


def test_cif_lazy_block_display_cache_reuses_same_ref(tmp_path: Path, monkeypatch) -> None:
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

    calls: list[str] = []

    def fake_build_initial_display(crystal, *, color_by_molecule=False):  # noqa: ANN001, ANN202
        calls.append(str(getattr(crystal, "name", "")))
        return Molecule(
            name=f"resolved-{crystal.name}",
            path=str(path),
            atoms=[Atom("C", 0.0, 0.0, 0.0)],
            bonds=[],
            source_format="cif",
            read_only=True,
            metadata={"crystal_structure": crystal, "from_fake_builder": True},
        )

    monkeypatch.setattr(cif_lazy_display, "build_initial_cif_display_molecule", fake_build_initial_display)

    first = build_lazy_cif_block_placeholder(ref)
    second = build_lazy_cif_block_placeholder(ref)

    resolve_lazy_cif_block_molecule(first)
    resolve_lazy_cif_block_molecule(second)

    assert calls == ["one"]
    assert first.metadata["cif_lazy_block_resolved"] is True
    assert second.metadata["cif_lazy_block_resolved"] is True
    assert first.metadata.get("cif_lazy_block_display_cache_hit") is False
    assert second.metadata.get("cif_lazy_block_display_cache_hit") is True
    assert [atom.symbol for atom in second.atoms] == ["C"]


def test_cif_lazy_display_call_site_uses_policy_helper() -> None:
    source = Path("molecule_editor/gui/cif_lazy_selection.py").read_text(encoding="utf-8")
    assert "should_defer_lazy_cif_block_resolution" in source
    assert "tree_navigation_deferred_cif_lazy_block" in source
    assert "cif_lazy_block_cache_hit" in source


def test_cif_reload_does_not_reuse_display_from_changed_source(tmp_path: Path) -> None:
    from molecule_editor.crystal.cif_lazy_display import build_lazy_cif_block_placeholder, resolve_lazy_cif_block_molecule
    from molecule_editor.crystal.cif_reader import read_cif_block_refs

    path = tmp_path / "changed.cif"
    initial = _tiny_cif().encode("utf-8")
    path.write_bytes(initial)
    [ref] = read_cif_block_refs(str(path))
    old = resolve_lazy_cif_block_molecule(build_lazy_cif_block_placeholder(ref))

    updated = initial.replace(b"C1 C 0 0 0", b"C1 C 1 0 0")
    path.write_bytes(updated)
    [ref] = read_cif_block_refs(str(path))
    current = resolve_lazy_cif_block_molecule(build_lazy_cif_block_placeholder(ref))

    assert old.atoms[0].x == 0.0
    assert current.atoms[0].x == 5.0
    assert old.metadata["crystal_structure"].metadata["cif_source_sha256"] == sha256(initial).hexdigest()
    assert current.metadata["crystal_structure"].metadata["cif_source_sha256"] == sha256(updated).hexdigest()
