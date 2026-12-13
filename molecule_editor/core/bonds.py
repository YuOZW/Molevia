from __future__ import annotations

from molecule_editor.config import elements as element_config
from molecule_editor.config.constants import MAX_ATOMS
from molecule_editor.core.arrays import molecule_positions
from molecule_editor.core.models import Bond, Molecule
from molecule_editor.native import record_native_call
from molecule_editor.native.bonds import infer_molecule_bonds_native
from molecule_editor.core.startup_trace import startup_span
from molecule_editor.utils.lazy_numpy import np

SMALL_MOLECULE_BOND_INFERENCE_ATOM_LIMIT = 256
_BOND_DISTANCE_SCALE = 1.25
_BOND_DISTANCE_MARGIN = 0.10
_MIN_BOND_DISTANCE = 0.35


def _covalent_radii_for_atoms(mol: Molecule) -> list[float]:
    return [float(element_config.ELEMENT_CONFIG.covalent_radius(atom.symbol)) for atom in mol.atoms]


def _infer_bonds_pairwise(mol: Molecule, covalent_radii: list[float]) -> None:
    """Infer bonds for small molecules without importing SciPy.

    Importing scipy.spatial.cKDTree dominates launch-then-open and
    double-click-open timings for tiny XYZ files.  A direct O(n^2) pass is
    cheaper for small molecules and follows the same distance thresholds as
    the cKDTree/vectorized path below.
    """
    atoms = mol.atoms
    min_d2 = _MIN_BOND_DISTANCE * _MIN_BOND_DISTANCE
    bonds: list[Bond] = []
    for i in range(len(atoms) - 1):
        ai = atoms[i]
        ri = covalent_radii[i]
        for j in range(i + 1, len(atoms)):
            aj = atoms[j]
            dx = float(aj.x) - float(ai.x)
            dy = float(aj.y) - float(ai.y)
            dz = float(aj.z) - float(ai.z)
            d2 = dx * dx + dy * dy + dz * dz
            threshold = _BOND_DISTANCE_SCALE * (ri + covalent_radii[j]) + _BOND_DISTANCE_MARGIN
            if d2 > min_d2 and d2 < threshold * threshold:
                bonds.append(Bond(i, j, 1))
    mol.bonds = bonds
    record_native_call("infer_molecule_bonds", "python_pairwise")


def _max_bond_search_cutoff(covalent_radii: list[float]) -> float:
    radii_array = np.asarray(covalent_radii, dtype=np.float32)
    max_radius = float(np.max(radii_array)) if radii_array.size else 0.77
    return float(np.float32(_BOND_DISTANCE_SCALE * (2.0 * max_radius) + _BOND_DISTANCE_MARGIN))


def _set_bonds_from_pairs(mol: Molecule, pairs: list[tuple[int, int]]) -> None:
    mol.bonds = [Bond(int(i), int(j), 1) for i, j in pairs]


def _infer_bonds_native(mol: Molecule, covalent_radii: list[float]) -> bool:
    positions = molecule_positions(mol, dtype=np.float64)
    pairs = infer_molecule_bonds_native(
        positions,
        covalent_radii,
        max_cutoff=_max_bond_search_cutoff(covalent_radii),
        scale=_BOND_DISTANCE_SCALE,
        margin=_BOND_DISTANCE_MARGIN,
        min_distance=_MIN_BOND_DISTANCE,
    )
    if pairs is None:
        return False
    _set_bonds_from_pairs(mol, pairs)
    return True


def _infer_bonds_scipy(mol: Molecule, covalent_radii: list[float]) -> None:
    # SciPy is relatively expensive to import; delay it until a molecule is
    # large enough that the cKDTree path is expected to pay for its import cost.
    from scipy.spatial import cKDTree

    record_native_call("infer_molecule_bonds", "scipy_fallback")

    positions = molecule_positions(mol, dtype=np.float32)
    radii_array = np.asarray(covalent_radii, dtype=np.float32)
    max_threshold = np.float32(_max_bond_search_cutoff(covalent_radii))
    min_d2 = np.float32(_MIN_BOND_DISTANCE * _MIN_BOND_DISTANCE)

    tree = cKDTree(positions, leafsize=32, compact_nodes=True, balanced_tree=True)
    pairs = tree.query_pairs(float(max_threshold), output_type="ndarray")
    pairs = np.asarray(pairs, dtype=np.int64).reshape(-1, 2)
    if pairs.size == 0:
        mol.bonds = []
        return

    pi = pairs[:, 0]
    pj = pairs[:, 1]
    diff = positions[pj] - positions[pi]
    d2 = np.einsum("ij,ij->i", diff, diff, dtype=np.float32)
    threshold = np.float32(_BOND_DISTANCE_SCALE) * (radii_array[pi] + radii_array[pj]) + np.float32(_BOND_DISTANCE_MARGIN)
    mask = (d2 > min_d2) & (d2 < threshold * threshold)
    filtered = pairs[mask]
    mol.bonds = [Bond(int(i), int(j), 1) for i, j in filtered]


def infer_bonds(mol: Molecule) -> None:
    """Infer covalent bonds with a SciPy-free path for small molecules."""
    n = len(mol.atoms)
    with startup_span("bonds.infer_bonds", atom_count=n):
        if n < 2:
            mol.bonds = []
            return
        if n > MAX_ATOMS:
            raise ValueError(f"Bond inference is limited to {MAX_ATOMS:,} atoms")

        covalent_radii = _covalent_radii_for_atoms(mol)
        if n <= SMALL_MOLECULE_BOND_INFERENCE_ATOM_LIMIT:
            with startup_span("bonds.python_pairwise", atom_count=n):
                _infer_bonds_pairwise(mol, covalent_radii)
            return

        with startup_span("bonds.native", atom_count=n):
            native_applied = _infer_bonds_native(mol, covalent_radii)
        if native_applied:
            return

        with startup_span("bonds.scipy_fallback", atom_count=n):
            _infer_bonds_scipy(mol, covalent_radii)
