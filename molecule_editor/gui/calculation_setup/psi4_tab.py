from __future__ import annotations

"""Stage 15 PSI4 tab defaults.

The actual large Qt tab will be added later; these Qt-free defaults let the
current compatibility dialog and tests share one source of truth.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Psi4TabDefaults:
    methods: tuple[str, ...] = ("b3lyp", "pbe0", "hf", "mp2")
    basis_sets: tuple[str, ...] = ("def2-svp", "def2-tzvp", "6-31g(d)", "cc-pvdz")
    references: tuple[str, ...] = ("rhf", "uhf", "rohf")
