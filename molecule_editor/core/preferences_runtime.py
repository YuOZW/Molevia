from __future__ import annotations

"""Qt-independent adapters from persistent Preferences to runtime contracts."""

from pathlib import Path
import re
import shutil

from molecule_editor.core.document_options import DocumentLoadOptions
from molecule_editor.core.preferences import CrystalDisplayPreferences, FileLoadingPreferences, ProgramPathPreferences


def document_load_options_from_preferences(
    preferences: FileLoadingPreferences,
    *,
    crystal_display_preferences: CrystalDisplayPreferences | None = None,
    auto_bond_order_inference: str = "conservative",
    parser_progress_callback=None,
    parser_cancel_token=None,
) -> DocumentLoadOptions:
    disorder = "all" if str(preferences.cif_disorder_mode).strip().lower() in {"all", "all_components"} else "representative"
    return DocumentLoadOptions(
        read_intermediate_geometries=bool(preferences.read_intermediate_geometries),
        infer_weak_bonds=bool(preferences.infer_weak_bonds),
        preserve_pdb_residue_info=bool(preferences.keep_pdb_residue_info),
        preserve_sdf_properties=bool(preferences.keep_sdf_properties),
        cif_disorder_mode=disorder,
        cif_color_by_molecule=bool(getattr(crystal_display_preferences, "color_by_molecule", False)),
        auto_bond_order_inference=auto_bond_order_inference,
        parser_progress_callback=parser_progress_callback,
        parser_cancel_token=parser_cancel_token,
    )


def remote_memory_gb(value: object, *, default: int = 8) -> int:
    """Parse Remote/HPC memory text into whole GiB for scheduler profiles."""

    text = str(value or "").strip().lower().replace(" ", "")
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)(gib|gb|mib|mb)?", text)
    if not match:
        return max(1, int(default))
    amount = float(match.group(1))
    unit = match.group(2) or "gb"
    if unit in {"mb", "mib"}:
        amount /= 1024.0
    return max(1, int(round(amount)))


def resolve_program_command(command: str) -> str:
    value = str(command or "").strip()
    if not value:
        return ""
    candidate = Path(value).expanduser()
    if candidate.is_file():
        return str(candidate)
    resolved = shutil.which(value)
    return str(resolved or "")


def validate_program_paths(preferences: ProgramPathPreferences) -> dict[str, bool]:
    return {
        "gaussian": bool(resolve_program_command(preferences.gaussian_command)),
        "formchk": bool(resolve_program_command(preferences.formchk_command)),
        "cubegen": bool(resolve_program_command(preferences.cubegen_command)),
        "xtb": bool(resolve_program_command(preferences.xtb_command)),
        "psi4": bool(resolve_program_command(preferences.psi4_command)),
        "lammps": bool(resolve_program_command(preferences.lammps_command)),
    }
