from __future__ import annotations

"""Gaussian keyword normalization and route-section helpers."""

from molecule_editor.core.calculation_input import GaussianOptions, JobType


GAUSSIAN_METHODS = [
    "B3LYP",
    "B3LYP-D3BJ",
    "PBE0",
    "PBE",
    "M06-2X",
    "wB97X-D",
    "HF",
    "MP2",
    "CCSD(T)",
    "ユーザー定義",
]
BASIS_SETS = ["6-31G(d)", "6-31+G(d,p)", "def2-SVP", "def2-TZVP", "cc-pVDZ", "cc-pVTZ", "未指定", "ユーザー定義"]
SOLVENT_METHODS = ["なし", "SMD", "IEFPCM", "CPCM", "PCM"]


def gaussian_method_keyword(method: str) -> str:
    method = method.strip()
    if method == "ユーザー定義" or not method:
        return "B3LYP"
    if method == "B3LYP-D3BJ":
        return "B3LYP"
    return method


def spin_prefix(spin_restriction: str) -> str:
    mapping = {"制限": "R", "非制限": "U", "制限開核": "RO", "restricted": "R", "unrestricted": "U", "ro": "RO"}
    return mapping.get(spin_restriction.strip(), "")


def method_basis_keyword(options: GaussianOptions) -> str:
    method = spin_prefix(options.spin_restriction) + gaussian_method_keyword(options.method)
    basis = options.basis.strip()
    if basis and basis not in {"未指定", "ユーザー定義"}:
        return f"{method}/{basis}"
    if basis == "ユーザー定義":
        return f"{method}/Gen"
    return method


def job_keywords(job_type: JobType, options: GaussianOptions) -> list[str]:
    if job_type == JobType.ENERGY:
        return ["SP"]
    if job_type == JobType.OPTIMIZATION:
        return [opt_keyword(options)]
    if job_type == JobType.FREQUENCY:
        return [freq_keyword(options)]
    if job_type == JobType.OPT_FREQ:
        return [opt_keyword(options), freq_keyword(options)]
    if job_type == JobType.TD:
        return [td_keyword_for_job(options)]
    if job_type == JobType.NMR:
        return ["NMR"]
    if job_type == JobType.IRC:
        direction = options.irc_direction or "Forward"
        return [f"IRC=(CalcFC,{direction},MaxPoints={int(options.irc_maxpoints)})"]
    if job_type == JobType.SCAN:
        return [scan_keyword(options)]
    return ["Opt"]


def opt_keyword(options: GaussianOptions) -> str:
    parts: list[str] = []
    option = options.opt_option.strip()
    if option and option != "デフォルト":
        parts.append(option)
    if options.modredundant.lines:
        parts.append("ModRedundant")
    return "Opt" if not parts else "Opt=(" + ",".join(parts) + ")"


def freq_keyword(options: GaussianOptions) -> str:
    option = options.freq_option.strip()
    return "Freq" if option in {"", "デフォルト"} else f"Freq=({option})"


def scan_keyword(options: GaussianOptions) -> str:
    """Return a Gaussian relaxed-scan route keyword.

    Gaussian scans are represented by Opt=ModRedundant plus coordinate lines
    after the molecule block.  If the user also chose an Opt option, keep it
    inside the same Opt=(...) group.
    """

    opt = opt_keyword(options)
    if "ModRedundant" in opt:
        return opt
    option = options.opt_option.strip()
    if option and option != "デフォルト":
        return f"Opt=({option},ModRedundant)"
    return "Opt=ModRedundant"


def td_keyword_for_job(options: GaussianOptions) -> str:
    td = options.td
    nstates = int(td.nstates) if int(td.nstates) > 0 else 10
    root = int(td.root) if int(td.root) > 0 else 1
    parts = [f"NStates={nstates}", f"Root={root}"]
    spin = td.spin.strip()
    if spin and spin != "指定なし":
        parts.append(spin)
    return "TD=(" + ",".join(parts) + ")"


def dispersion_keyword(options: GaussianOptions) -> str:
    dispersion = options.dispersion.strip()
    mapping = {
        "D3BJ": "EmpiricalDispersion=GD3BJ",
        "D3": "EmpiricalDispersion=GD3",
        "D2": "EmpiricalDispersion=GD2",
    }
    if options.method.strip() == "B3LYP-D3BJ" and dispersion in {"", "なし"}:
        return "EmpiricalDispersion=GD3BJ"
    return mapping.get(dispersion, "")


def solvent_keyword(options: GaussianOptions) -> str:
    method = options.solvent_method.strip()
    solvent = options.solvent.strip()
    if method in {"", "なし"} or solvent in {"", "なし"}:
        return ""
    return f"SCRF=({method},Solvent={solvent})"


def td_keyword(options: GaussianOptions) -> str:
    td = options.td
    if not td.enabled:
        return ""
    parts = [f"NStates={int(td.nstates)}", f"Root={int(td.root)}"]
    spin = td.spin.strip()
    if spin and spin != "指定なし":
        parts.append(spin)
    return "TD=(" + ",".join(parts) + ")"


def scf_keyword(options: GaussianOptions) -> str:
    scf = options.scf
    parts: list[str] = []
    convergence = scf.convergence.strip()
    if convergence and convergence != "デフォルト":
        parts.append(convergence)
    if int(scf.max_cycles) != 128:
        parts.append(f"MaxCycle={int(scf.max_cycles)}")
    return "" if not parts else "SCF=(" + ",".join(parts) + ")"


def grid_keyword(options: GaussianOptions) -> str:
    grid = options.integral_grid.strip()
    if grid in {"", "デフォルト"}:
        return ""
    return f"Int={grid}"


def optional_combo_keyword(text: str, *, skip: set[str] | None = None) -> str:
    skip = skip or {"", "なし", "デフォルト"}
    value = text.strip()
    return "" if value in skip else value


def route_keywords(job_type: JobType, options: GaussianOptions) -> list[str]:
    parts = [method_basis_keyword(options)]
    parts.extend(job_keywords(job_type, options))
    for keyword in [
        dispersion_keyword(options),
        solvent_keyword(options),
        "" if job_type == JobType.TD else td_keyword(options),
        scf_keyword(options),
        grid_keyword(options),
        optional_combo_keyword(options.population, skip={"", "なし"}),
        optional_combo_keyword(options.guess, skip={"", "デフォルト"}),
    ]:
        if keyword:
            parts.append(keyword)
    parts.extend(part.strip() for part in options.extra_keywords if part.strip())
    return [part for part in parts if part]


def route_section(job_type: JobType, options: GaussianOptions, *, verbose: bool = True) -> str:
    prefix = "#p" if verbose else "#"
    return prefix + " " + " ".join(route_keywords(job_type, options))
