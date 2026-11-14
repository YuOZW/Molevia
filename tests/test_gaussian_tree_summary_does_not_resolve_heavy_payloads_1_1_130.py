from __future__ import annotations

from molecule_editor.core.gaussian_lazy import GaussianLazyDict
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.molecule_io import molecule_summary_text


def test_molecule_summary_does_not_resolve_lazy_gaussian_orbital_analysis() -> None:
    def resolver(*_args):  # noqa: ANN001, ANN202
        raise AssertionError("tree/side summary must not resolve orbital_analysis")

    lazy_orbitals = GaussianLazyDict(
        "job.log",
        0,
        100,
        "orbital_analysis",
        extra={"source": "gaussian_log", "source_label": "Gaussian log/out"},
        resolver=resolver,
    )
    mol = Molecule(
        name="Gaussian step",
        path="job.log",
        atoms=[Atom("H", 0.0, 0.0, 0.0)],
        source_format="gaussian_log",
        metadata={
            "document_kind": "calculation",
            "latest_energy_hartree": -0.5,
            "orbital_analysis": lazy_orbitals,
        },
    )

    text = molecule_summary_text(mol)

    assert "Molecular orbital level information" in text
    assert "deferred" in text
    assert lazy_orbitals.is_resolved is False


def test_lazy_dict_preview_access_does_not_resolve() -> None:
    lazy = GaussianLazyDict(
        "job.log",
        0,
        100,
        "orbital_analysis",
        extra={"source": "gaussian_log"},
        resolver=lambda *_args: {"orbitals": [1]},
    )

    assert lazy.peek("source") == "gaussian_log"
    assert lazy.has_preview_key("source") is True
    assert lazy.is_resolved is False
