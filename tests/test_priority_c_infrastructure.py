from pathlib import Path

import numpy as np

from molecule_editor.core.document_io import documents_to_molecules, load_structure_documents, read_structure_documents
from molecule_editor.core.documents import DocumentKind
from molecule_editor.core.models import CubeData
from molecule_editor.core.volumetric import VolumeGrid

ROOT = Path(__file__).resolve().parents[1]


def test_core_models_no_longer_imports_vtk_at_module_import_time() -> None:
    text = (ROOT / "molecule_editor" / "core" / "models.py").read_text(encoding="utf-8")

    assert "import vtkmodules" not in text
    cube = CubeData(path="dummy", image=object(), scalar_range=(-1.0, 1.0))
    assert cube.scalar_range == (-1.0, 1.0)


def test_backend_neutral_volume_grid_validates_shape_and_range() -> None:
    grid = VolumeGrid(
        dimensions=(2, 1, 2),
        origin=(0.0, 0.0, 0.0),
        axes=((0.5, 0.0, 0.0), (0.0, 0.5, 0.0), (0.0, 0.0, 0.5)),
        values=np.array([0.0, 1.0, -2.0, 3.0]),
    )

    assert grid.scalar_range == (-2.0, 3.0)
    assert grid.value_at_flat_index(1) == 1.0


def test_document_io_returns_typed_documents_and_preserves_molecule_compatibility() -> None:
    docs = read_structure_documents(ROOT / "tests" / "fixtures" / "structures" / "water.xyz")

    assert len(docs) == 1
    assert docs[0].kind is DocumentKind.MOLECULE
    assert docs[0].capabilities.geometry_editable is True
    assert documents_to_molecules(docs)[0].name == "water.xyz"


def test_document_load_result_reports_success_and_failure() -> None:
    ok = load_structure_documents(ROOT / "tests" / "fixtures" / "structures" / "water.xyz")
    bad = load_structure_documents(ROOT / "does-not-exist.xyz")

    assert ok.ok is True
    assert len(ok.molecules) == 1
    assert bad.ok is False
    assert bad.error


def test_application_vtk_imports_use_narrow_vtk_module_not_vtkmodules_all() -> None:
    offenders = []
    for path in (ROOT / "molecule_editor").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        stripped = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
        if "import vtkmodules.all" in stripped or "from vtkmodules.all" in stripped:
            offenders.append(path.relative_to(ROOT).as_posix())

    assert offenders == []
