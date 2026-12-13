"""Synthetic GRRM17 logs for testing record boundaries and long paths."""

from pathlib import Path


def _coordinates(atom_count: int, height: float = 0.0) -> str:
    # Separated H2 pairs provide predictable bonds. Shifting each structure
    # lets tests detect accidental reuse of coordinates from another record.
    return "".join(
        f"H {(index // 2) * 3.0 + (index % 2) * 0.74:.2f} 0 {height:.4f}\n"
        for index in range(atom_count)
    )


def write_min_log(directory: Path) -> Path:
    path = directory / "min.log"
    path.write_text(
        "Global Reaction Route Mapping (GRRM) Program\n# MIN/xtb\n"
        "# ITR. 45\n"
        + _coordinates(34)
        + "---Approximate EQ geometry (EQ 0)\n"
        + _coordinates(34, height=1.0),
        encoding="utf-8",
    )
    return path


def write_repath_log(directory: Path) -> Path:
    path = directory / "repath.log"
    nodes = "".join(
        f"# NODE {index}; Energy = -1.25\n" + _coordinates(24, height=index / 1000)
        for index in range(182)
    )
    path.write_text(
        "Global Reaction Route Mapping (GRRM) Program\n# RePATH/xtb\n"
        "# Geometry of EQ 11, SYMMETRY = C1\n"
        + _coordinates(24, height=1.0)
        + "Energy = -1.30\nOther coordinates\n"
        + _coordinates(24, height=2.0)
        + nodes
        + "---Approximate TS geometry (TS 1)\n"
        + _coordinates(24, height=3.0)
        + "# ITR. 25\n"
        + _coordinates(24, height=4.0)
        + "Optimized structure\n"
        + _coordinates(24, height=5.0),
        encoding="utf-8",
    )
    return path
