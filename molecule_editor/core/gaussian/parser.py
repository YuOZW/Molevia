from __future__ import annotations

from typing import List, Sequence

from molecule_editor.core.models import Molecule
from molecule_editor.core.gaussian.frequencies import frequencies_table, frequency_modes_from_molecules
from molecule_editor.core.gaussian.models import GaussianAnalysisSummary, TableData
from molecule_editor.core.gaussian.nmr import nmr_table_from_molecule
from molecule_editor.core.gaussian.populations import charge_table_from_molecule
from molecule_editor.core.gaussian.scans import energy_profile_from_molecules
from molecule_editor.core.gaussian.td import td_states_from_molecules, td_states_table


def gaussian_analysis_from_molecules(molecules: Sequence[Molecule]) -> GaussianAnalysisSummary:
    """Build a normalized analysis summary from existing Gaussian metadata.

    This is the stage-5 bridge between the legacy parser and the new smaller
    analysis modules.  It deliberately does not replace read_gaussian_log_all().
    """
    mols = list(molecules)
    if not mols:
        return GaussianAnalysisSummary()
    overview = (mols[0].metadata or {}).get("calculation_overview") or {}
    job_count = int(overview.get("job_count") or len({m.metadata.get("job_index") for m in mols if m.metadata.get("job_index") is not None}) or 1)
    freqs = tuple(frequency_modes_from_molecules(mols))
    states = tuple(td_states_from_molecules(mols))
    tables: List[TableData] = []
    if freqs:
        tables.append(frequencies_table(freqs))
    if states:
        tables.append(td_states_table(states))
    active = mols[-1]
    if active.metadata.get("mulliken_charges") or active.metadata.get("charge_populations") or (active.metadata.get("fchk") or {}).get("atomic_charges"):
        tables.append(charge_table_from_molecule(active))
    if active.metadata.get("nmr_shieldings"):
        tables.append(nmr_table_from_molecule(active))
    return GaussianAnalysisSummary(
        job_count=job_count,
        energy_points=tuple(energy_profile_from_molecules(mols)),
        frequencies=freqs,
        excited_states=states,
        tables=tuple(tables),
    )
