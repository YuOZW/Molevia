from __future__ import annotations

from molecule_editor.core.document_io import read_structure_documents
from molecule_editor.core.grrm17_reader import is_grrm17_output


def test_geometry_optimization_iteration_log_dispatches_to_grrm_reader(tmp_path) -> None:
    path = tmp_path / "mc_afir_iteration.log"
    path.write_text(
        "# Geometry optimization starting from a random structure\n"
        "OPTOPTOPTOPTOPTOPTOPTOPTOPTOPTOPTOPTOPTOPTOPTOPTOPTOPTOPTOPTOPTOPTOPTOPTO\n"
        "# ITR. 0\n"
        "Cu 0.0 0.0 0.0\n"
        "O 0.0 0.0 1.2\n"
        "Energy = -1954.4\n"
        "# ITR. 1\n"
        "Cu 0.1 0.0 0.0\n"
        "O 0.1 0.0 1.2\n"
        "Energy = -1954.5\n",
        encoding="utf-8",
    )

    assert is_grrm17_output(path) is True
    documents = read_structure_documents(path)

    assert len(documents) == 2
    assert [doc.molecule.metadata["grrm17"]["label"] for doc in documents] == ["Iteration 0", "Iteration 1"]
    assert all(doc.molecule.source_format == "grrm17_log" for doc in documents)
    assert all(doc.molecule.read_only for doc in documents)


def test_path_top_ts_list_dispatches_to_grrm_reader(tmp_path) -> None:
    path = tmp_path / "path_top.log"
    path.write_text(
        "List of Path Top (Approximate TS) Structures\n"
        "# Geometry of TS 7, SYMMETRY = C1\n"
        "C 0.0 0.0 0.0\nH 0.0 0.0 1.0\nEnergy = -1.25\n",
        encoding="utf-8",
    )

    documents = read_structure_documents(path)

    assert len(documents) == 1
    assert documents[0].molecule.metadata["grrm17"]["label"] == "TS 7"
    assert documents[0].molecule.metadata["grrm17"]["symmetry"] == "C1"
    assert documents[0].molecule.metadata["grrm17"]["energy_hartree"] == -1.25


def test_lup_top_approximate_geometry_dispatches_to_grrm_reader(tmp_path) -> None:
    path = tmp_path / "lup_top.log"
    path.write_text(
        "TOP Geometries along the LUP path\n\n"
        "---Approximate TS geometry (NODE 12)\n"
        "C 0.0 0.0 0.0\nH 0.0 0.0 1.0\nEnergy = -1.5\n",
        encoding="utf-8",
    )

    documents = read_structure_documents(path)

    assert len(documents) == 1
    assert documents[0].molecule.metadata["grrm17"]["label"] == "TS 12"
    assert documents[0].molecule.metadata["grrm17"]["energy_hartree"] == -1.5


def test_irc_iteration_log_dispatches_to_grrm_reader(tmp_path) -> None:
    path = tmp_path / "irc_iteration.log"
    path.write_text(
        "IRCIRCIRCIRCIRCIRCIRCIRCIRCIRCIRCIRCIRCIRCIRCIRCIRCIRC\n"
        "# ITR. 0\nC 0.0 0.0 0.0\nH 0.0 0.0 1.0\nEnergy = -2.0\n",
        encoding="utf-8",
    )

    documents = read_structure_documents(path)

    assert len(documents) == 1
    assert documents[0].molecule.metadata["grrm17"]["label"] == "Iteration 0"
    assert len(documents[0].molecule.atoms) == 2
