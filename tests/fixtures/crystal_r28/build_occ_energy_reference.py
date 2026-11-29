"""Adapt native OCC 0.9.7 CE-HF pair energies without recalculating them."""

from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys

import gemmi
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from molecule_editor.crystal.cif_reader import read_cif_crystal


HERE = Path(__file__).resolve().parent
COMPONENTS = {
    "Coulomb": "electrostatic",
    "Dispersion": "dispersion",
    "Exchange": "exchange",
    "Polarization": "polarization",
    "Repulsion": "repulsion",
    "Total": "total",
}


def adapt(reference):
    source = reference / "acetic_ce_hf.json"
    cif = reference / "acetic_acid.cif"
    raw = json.loads(source.read_text(encoding="utf-8"))
    block = gemmi.cif.read_file(str(cif)).sole_block()
    structure = gemmi.make_small_structure_from_block(block)
    # Only the operation index convention comes from Molevia. Coordinates
    # remain independently reconstructed from the native OCC and Gemmi data.
    crystal = read_cif_crystal(str(cif))
    operations = [gemmi.Op(operation.text) for operation in crystal.symmetry_ops]
    digest = sha256(cif.read_bytes()).hexdigest()
    cell_atoms = raw["crystal"]["unit cell atoms"]
    cartesian = np.asarray(cell_atoms["cartesian positions"]).T
    asymmetric = cell_atoms["asymmetric atom index"]
    site_fracs = [np.array(site.fract.tolist()) for site in structure.sites]

    def endpoint(offsets):
        identifiers, positions = [], []
        for unit_index, a, b, c in offsets:
            site_index = asymmetric[unit_index]
            cart = cartesian[unit_index] + np.array(list(structure.cell.orthogonalize(gemmi.Fractional(a, b, c))))
            frac = np.array(structure.cell.fractionalize(gemmi.Position(*cart)).tolist())
            candidates = []
            for operation_index, operation in enumerate(operations):
                operated = np.array(operation.apply_to_xyz(site_fracs[site_index]))
                shift = np.rint(frac - operated).astype(int)
                if np.allclose(frac, operated + shift, atol=1e-9, rtol=0):
                    candidates.append((operation_index, shift.tolist()))
            if len(candidates) != 1:
                raise ValueError("OCC atom image is not uniquely mapped to the original CIF")
            operation_index, shift = candidates[0]
            identifiers.append(json.dumps([digest, block.name, site_index, operation_index, shift],
                                          separators=(",", ":")))
            positions.append(cart.tolist())
        return identifiers, positions

    pairs, evidence = [], []
    for index, pair in enumerate(raw["pairs"][0]):
        first, xyz_first = endpoint(pair["uc_atom_offsets"][0])
        second, xyz_second = endpoint(pair["uc_atom_offsets"][1])
        pair_id = f"OCC-{index + 1:02}"
        energies = {COMPONENTS[key]: value for key, value in pair["energies"].items()}
        pairs.append({"id": pair_id, "first": first, "second": second, "energies": energies})
        evidence.append({"id": pair_id, "native_label": pair["Label"], "native_unique_index": pair["Unique Index"],
                         "first_xyz": xyz_first, "second_xyz": xyz_second,
                         "first_centroid": np.mean(xyz_first, axis=0).tolist(),
                         "second_centroid": np.mean(xyz_second, axis=0).tolist(),
                         "energies": energies})
    payload = {
        "format": "molevia-energy-framework", "schema_version": 1, "name": "Acetic acid OCC CE-HF",
        "target": {"source_sha256": digest, "data_block": block.name},
        "model": "CE-HF", "software": "OCC", "software_version": "0.9.7 (c9803d157)",
        "provenance": {
            "source": "https://github.com/peterspackman/occ/releases/tag/v0.9.7",
            "native_output_sha256": sha256(source.read_bytes()).hexdigest(),
            "calculation": "occ elat acetic_acid.cif --model ce-hf --radius 4 --radius-increment 4 --all-pairs",
            "geometry": "Original CIF coordinates, neutral singlet, hydrogen normalization disabled",
            "neighbor_cutoff": "Minimum atom-atom distance 4 angstrom",
        },
        "energy_unit": "kJ/mol", "sign_convention": "negative_attractive",
        "components": list(COMPONENTS.values()), "pairs": pairs,
    }
    HERE.mkdir(exist_ok=True)
    shutil.copyfile(cif, HERE / "acetic_acid.cif")
    (HERE / "acetic_ce_hf.energy.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    native = {"model": raw["model"], "title": raw["title"], "pairs": raw["pairs"]}
    (HERE / "occ_ce_hf_pairs.json").write_text(json.dumps(native, separators=(",", ":")) + "\n", encoding="utf-8")
    report = {"source_cif_sha256": digest, "raw_output_sha256": sha256(source.read_bytes()).hexdigest(),
              "unit": "kJ/mol", "pair_count": len(pairs), "unique_pair_count": len({pair["native_unique_index"] for pair in evidence}),
              "pairs": evidence}
    (HERE / "reference.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    adapt(Path(sys.argv[1]).resolve())
