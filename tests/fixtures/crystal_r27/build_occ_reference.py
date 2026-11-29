"""Adapt independently computed OCC 0.9.7 outputs to R26 VTP fixtures.

Run with the Molevia Python and a directory containing the public acetic-acid
CIF, interior/environment XYZ inputs, and OCC ASCII PLY outputs. This adapter
does not generate the stockholder surface or use Molevia's analysis routines.
"""

from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
from vtkmodules.vtkCommonCore import vtkPoints, vtkStringArray
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
from vtkmodules.vtkIOXML import vtkXMLPolyDataWriter


HERE = Path(__file__).resolve().parent
RADII = {"H": 1.20, "C": 1.70, "O": 1.52}


def read_ply(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    stop = lines.index("end_header")
    fields = []
    for line in lines[:stop]:
        if line.startswith("element vertex"):
            count = int(line.split()[-1])
        elif line.startswith("element face"):
            break
        elif line.startswith("property "):
            fields.append(line.split()[-1])
    values = np.loadtxt(lines[stop + 1:stop + count + 1])
    faces = np.loadtxt(lines[stop + count + 1:], dtype=np.int64)[:, 1:]
    return dict(zip(fields, values.T)), faces


def read_xyz(path):
    rows = [line.split() for line in path.read_text(encoding="utf-8").splitlines()[2:]]
    return np.array([row[0] for row in rows]), np.array([row[1:] for row in rows], dtype=float)


def properties(points, inner, outer, elements_i, elements_e):
    result = {}
    for prefix, atoms, elements in (("i", inner, elements_i), ("e", outer, elements_e)):
        # Brute-force NumPy implementation is independent of the production
        # periodic-image builder, spatial search and fingerprint accumulator.
        distances = np.linalg.norm(points[:, None, :] - atoms[None, :, :], axis=2)
        indices = np.argmin(distances, axis=1)
        result["d" + prefix] = distances[np.arange(len(points)), indices]
        result["element_" + prefix] = elements[indices]
    result["d_norm"] = sum((result["d" + side] - np.array([RADII[element] for element in result["element_" + side]]))
                            / np.array([RADII[element] for element in result["element_" + side]]) for side in ("i", "e"))
    return result


def main(reference):
    from molecule_editor.crystal.cif_reader import read_cif_crystal
    from molecule_editor.crystal.external_field import field_structure_identity
    from molecule_editor.crystal.figure_state import display_instance_ids
    from molecule_editor.core.models import Atom, Molecule

    source = reference / "acetic_acid.cif"
    (HERE / source.name).write_bytes(source.read_bytes())
    crystal = read_cif_crystal(str(HERE / source.name))
    positions = [crystal.cell.frac_to_cartesian(site.frac) for site in crystal.sites_asym]
    molecule = Molecule("acetic acid", str(source), [Atom(site.element, *xyz) for site, xyz in zip(crystal.sites_asym, positions)],
                        metadata={"crystal_structure": crystal, "crystal_instances": [
                            {"site_index": i, "symop_index": 0, "cell_shift": [0, 0, 0]} for i in range(len(positions))]})
    elements_i, inner = read_xyz(reference / "interior.xyz")
    elements_e, outer = read_xyz(reference / "environment.xyz")
    report = {"source_cif_sha256": sha256(source.read_bytes()).hexdigest(), "software": "OCC", "software_version": "0.9.7 (c9803d157)",
              "reference_convention": "nearest nucleus di/de, corresponding nucleus vdW radius; triangle-centroid area quadrature",
              "resolutions": {}}
    for separation in (.3, .15):
        fields, faces = read_ply(reference / f"acetic_{separation}.ply")
        external_points = np.column_stack([fields[axis] for axis in "xyz"])
        points = external_points.astype(np.float32).astype(float)
        mesh = vtkPolyData()
        vtk_points = vtkPoints()
        vtk_points.SetData(numpy_to_vtk(points.astype(np.float32), deep=True))
        mesh.SetPoints(vtk_points)
        cells = vtkCellArray()
        cells.SetData(numpy_to_vtkIdTypeArray(np.arange(0, faces.size + 1, 3), deep=True),
                      numpy_to_vtkIdTypeArray(faces.ravel(), deep=True))
        mesh.SetPolys(cells)
        for name, values in fields.items():
            if name not in {"di", "de", "di_idx", "de_idx", "dnorm"}:
                continue
            dtype = np.int32 if name.endswith("_idx") else np.float32
            data = numpy_to_vtk(values.astype(dtype), deep=True)
            data.SetName("OCC_" + name)
            mesh.GetPointData().AddArray(data)
        mesh.GetPointData().SetActiveScalars("OCC_dnorm")
        manifest = {"definition": "promolecule/procrystal", "isovalue": .5,
                    "density_model": "spherical free-atom Slater densities, Thakkar",
                    "density_source": "https://github.com/peterspackman/occ/blob/v0.9.7/src/slater/promolecule.cpp",
                    "software": "OCC", "software_version": "0.9.7 (c9803d157)", "resolution": separation,
                    "environment": {"cutoff_angstrom": 12},
                    "policies": {"hydrogen": "as_cif", "occupancy": "full_only", "disorder": "ordered_only"},
                    "target_instances": display_instance_ids(molecule),
                    "vdw_radii": {"source": "OCC 0.9.7 element.cpp H/C/O table", "values": RADII},
                    "bin_edges": {"di": np.linspace(0, 5, 101).tolist(), "de": np.linspace(0, 5, 101).tolist()}}
        metadata = {"coordinate_system": "cartesian", "coordinate_unit": "angstrom", "quantity": "unknown", "scalar_unit": "unknown",
                    "target": field_structure_identity(molecule), "cell": crystal.cell.frac_to_cart.tolist(), "hirshfeld": manifest,
                    "provenance": {"method": "OCC external Hirshfeld .5 surface", "source": "chmpy acetic_acid.cif"}}
        encoded = vtkStringArray()
        encoded.SetName("MoleviaFieldMetadata")
        encoded.InsertNextValue(json.dumps(metadata))
        mesh.GetFieldData().AddArray(encoded)
        target = HERE / f"acetic_{separation}.vtp"
        writer = vtkXMLPolyDataWriter()
        writer.SetFileName(str(target))
        writer.SetInputData(mesh)
        writer.SetDataModeToAppended()
        writer.SetEncodeAppendedData(False)
        writer.SetCompressorTypeToZLib()
        assert writer.Write()
        vertices = points[faces]
        areas = np.linalg.norm(np.cross(vertices[:, 1] - vertices[:, 0], vertices[:, 2] - vertices[:, 0]), axis=1) / 2
        centroid = properties(vertices.mean(axis=1), inner, outer, elements_i, elements_e)
        pairs = defaultdict(float)
        for ei, ee, area in zip(centroid["element_i"], centroid["element_e"], areas):
            pairs[f"{ei}/{ee}"] += float(area)
        vertex = properties(points, inner, outer, elements_i, elements_e)
        sample_indices = np.linspace(0, len(points) - 1, 12, dtype=int)
        report["resolutions"][str(separation)] = {"vertices": len(points), "triangles": len(faces), "area": float(areas.sum()),
                    "pair_percent": {key: value / areas.sum() * 100 for key, value in sorted(pairs.items())},
                    "vertex_di_occ_max_error": float(np.max(abs(vertex["di"] - fields["di"]))),
                    "vertex_de_occ_max_error": float(np.max(abs(vertex["de"] - fields["de"]))),
                    "native_occ_dnorm_convention_max_difference": float(np.max(abs(vertex["d_norm"] - fields["dnorm"]))),
                    "coordinate_rounding_max_error": float(np.max(abs(points - external_points))),
                    "sample_indices": sample_indices.tolist(),
                    "sample_external_xyz": external_points[sample_indices].tolist(),
                    "sample_di": vertex["di"][sample_indices].tolist(),
                    "sample_de": vertex["de"][sample_indices].tolist(),
                    "sample_d_norm": vertex["d_norm"][sample_indices].tolist()}
    (HERE / "reference.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[2]))
    main(Path(sys.argv[1]))
