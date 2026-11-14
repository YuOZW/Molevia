from __future__ import annotations

from typing import List, Sequence

from molecule_editor.core.models import Molecule
from molecule_editor.core.gaussian.models import EnergyPoint
from molecule_editor.core.gaussian.scans import energy_profile_from_molecules


def irc_profile_from_molecules(molecules: Sequence[Molecule]) -> List[EnergyPoint]:
    """Return IRC points, sorted by Gaussian IRC step when present."""
    frames = [m for m in molecules if str((m.metadata or {}).get("job_type") or "") == "IRC"]
    return energy_profile_from_molecules(frames or molecules)
