"""Produce independent OCC meshes from the upstream chmpy acetic-acid CIF."""

from itertools import product
from pathlib import Path
import json
import subprocess
import sys

import gemmi
import numpy as np


ROOT = Path(sys.argv[1]).resolve()


def main():
    block = gemmi.cif.read_file(str(ROOT / "acetic_acid.cif")).sole_block()
    crystal = gemmi.make_small_structure_from_block(block)
    operations = [gemmi.Op(text) for text in block.find_values("_symmetry_equiv_pos_as_xyz")]
    positions = np.array([list(crystal.cell.orthogonalize(site.fract)) for site in crystal.sites])
    elements = [site.element.name for site in crystal.sites]
    exterior = []
    exterior_ids = []
    for shift in product(range(-3, 4), repeat=3):
        for op_index, operation in enumerate(operations):
            if shift == (0, 0, 0) and op_index == 0:
                continue
            for site_index, site in enumerate(crystal.sites):
                frac = np.array(operation.apply_to_xyz(site.fract.tolist())) + shift
                xyz = np.array(list(crystal.cell.orthogonalize(gemmi.Fractional(*frac))))
                if np.linalg.norm(positions - xyz, axis=1).min() <= 12.0:
                    exterior.append((site.element.name, *xyz))
                    exterior_ids.append([site_index, op_index, list(shift)])
    for name, atoms in (("interior", [(element, *xyz) for element, xyz in zip(elements, positions)]),
                        ("environment", exterior)):
        rows = [str(len(atoms)), "acetic_acid.cif, original X-H, periodic exterior cutoff 12 angstrom"]
        rows += [f"{element} {x:.12g} {y:.12g} {z:.12g}" for element, x, y, z in atoms]
        (ROOT / f"{name}.xyz").write_text("\n".join(rows) + "\n", encoding="utf-8")
    exe = ROOT / "occ-0.9.7-windows-x86_64/bin/occ.exe"
    commands = []
    for separation in (.3, .15):
        target = ROOT / f"acetic_{separation}.ply"
        command = [str(exe), "isosurface", str(ROOT / "interior.xyz"), str(ROOT / "environment.xyz"),
                   "--kind", "hirshfeld", "--isovalue", "0.5", "--separation", str(separation),
                   "--ascii", "-o", str(target)]
        result = subprocess.run(command, capture_output=True, text=True, timeout=120)
        (ROOT / f"occ_{separation}.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)
        commands.append(command)
    (ROOT / "environment_ids.json").write_text(json.dumps(exterior_ids), encoding="utf-8")
    (ROOT / "commands.json").write_text(json.dumps(commands, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
