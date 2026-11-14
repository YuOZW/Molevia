from molecule_editor.core.fragment_library import FragmentLibrary, default_fragment_templates
from molecule_editor.core.models import Atom, Molecule


def test_default_fragment_library_contains_stage17_common_fragments() -> None:
    templates = default_fragment_templates()
    for key in ["methyl", "ethyl", "phenyl", "cyclohexyl", "cyano"]:
        assert key in templates
    assert templates["phenyl"].category == "ring-aromatic"


def test_user_fragment_roundtrip(tmp_path) -> None:
    lib = FragmentLibrary()
    mol = Molecule("frag", "", [Atom("C", 0, 0, 0), Atom("H", 1, 0, 0)])
    lib.add_user_template_from_molecule(mol, template_id="user_frag", leaving_atom_indices=(1,))
    path = tmp_path / "fragments.json"
    lib.save_user_templates(path)
    loaded = FragmentLibrary(templates={})
    loaded.load_user_templates(path)
    assert loaded.get("user_frag").name == "frag"
