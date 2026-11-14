from __future__ import annotations

from molecule_editor.core.models import Molecule
from molecule_editor.utils.lazy_numpy import np


def molecule_positions(mol: Molecule, dtype: object = None) -> np.ndarray:
    if dtype is None:
        dtype = np.float32
    if not mol.atoms:
        return np.empty((0, 3), dtype=dtype)
    return np.asarray([atom.pos() for atom in mol.atoms], dtype=dtype)
