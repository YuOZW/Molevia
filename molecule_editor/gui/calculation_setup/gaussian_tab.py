from __future__ import annotations

"""Gaussian setup constants shared by the compatibility dialog and tests."""

from molecule_editor.core.gaussian_keywords import GAUSSIAN_METHODS, BASIS_SETS, SOLVENT_METHODS

SPIN_RESTRICTIONS = ["デフォルトスピン", "制限", "非制限", "制限開核"]
DISPERSION_OPTIONS = ["なし", "D3BJ", "D3", "D2"]
SCF_OPTIONS = ["デフォルト", "Tight", "VeryTight", "QC", "XQC"]
GRID_OPTIONS = ["デフォルト", "UltraFine", "SuperFineGrid", "Fine", "Coarse"]
OPT_OPTIONS = ["デフォルト", "Loose", "Tight", "VeryTight", "CalcFC", "CalcAll", "TS", "QST2", "QST3"]
FREQ_OPTIONS = ["デフォルト", "NoRaman", "Raman", "Anharmonic"]
POPULATION_OPTIONS = ["なし", "Pop=Full", "Pop=NBO", "Pop=MK", "Pop=Hirshfeld"]
GUESS_OPTIONS = ["デフォルト", "Guess=Huckel", "Guess=Mix", "Guess=Read"]
