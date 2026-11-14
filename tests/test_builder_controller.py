from molecule_editor.core.edit_history import GeometryEditHistory
from molecule_editor.core.fragment_templates import builtin_fragment_templates
from molecule_editor.core.models import Atom, Bond, Molecule
from molecule_editor.gui.builder_controller import BuilderController
from molecule_editor.gui.builder_palette import BuilderPaletteItem, filter_palette_items, group_palette_items


def test_builder_controller_attaches_fragment_and_invokes_callback() -> None:
    mol = Molecule("methane", "", [Atom("C", 0, 0, 0), Atom("H", 1, 0, 0)], [Bond(0, 1)])
    changed = []
    controller = BuilderController(GeometryEditHistory(), on_changed=lambda m: changed.append(m.name))

    result = controller.attach_fragment(mol, 0, builtin_fragment_templates()["hydroxy"])

    assert result.changed is True
    assert len(controller.history.undo[id(mol)]) == 1
    assert changed == ["methane"]


def test_builder_palette_items_can_be_grouped_and_filtered() -> None:
    items = [BuilderPaletteItem("methyl", "Methyl", "fragment", "alkyl"), BuilderPaletteItem("oh", "Hydroxy", "fragment", "hetero")]

    grouped = group_palette_items(items)
    filtered = filter_palette_items(items, "hyd")

    assert list(grouped) == ["alkyl", "hetero"]
    assert [item.item_id for item in filtered] == ["oh"]
