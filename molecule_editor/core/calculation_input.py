from __future__ import annotations

"""Backend-neutral calculation input model.

The classes in this module intentionally do not import Qt or VTK.  They are
shared by the calculation setup dialog, tests, and future command-line/export
code so Gaussian/xTB input generation can evolve without growing the GUI file.
"""

from dataclasses import dataclass, field, replace
from enum import Enum
import re
from typing import Iterable, Sequence

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.core.molecule_io import SYMBOL_TO_ATOMIC_NUMBER
from molecule_editor.core.psi4_options import Psi4Options
from molecule_editor.core.lammps_options import LammpsOptions


class Program(str, Enum):
    GAUSSIAN = "Gaussian"
    GRRM17 = "GRRM17"
    XTB = "xTB"
    PSI4 = "PSI4"
    LAMMPS = "LAMMPS"




def program_id(program: Program | str) -> str:
    """Return the stable program-registry id for a calculation input program."""

    text = program.value if isinstance(program, Program) else str(program)
    from molecule_editor.core.program_registry import normalize_program_id

    return normalize_program_id(text)


class JobType(str, Enum):
    ENERGY = "energy"
    OPTIMIZATION = "optimization"
    FREQUENCY = "frequency"
    OPT_FREQ = "optimization_frequency"
    TD = "td"
    NMR = "nmr"
    IRC = "irc"
    SCAN = "scan"


class IssueSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True)
class Coordinate:
    symbol: str
    x: float
    y: float
    z: float

    @classmethod
    def from_atom(cls, atom: Atom) -> "Coordinate":
        return cls(atom.symbol, float(atom.x), float(atom.y), float(atom.z))

    def gaussian_line(self) -> str:
        return f"{self.symbol:<2s} {self.x:>12.6f} {self.y:>12.6f} {self.z:>12.6f}"

    def xyz_line(self) -> str:
        return self.gaussian_line()


@dataclass(frozen=True)
class Link0Options:
    chk: str = ""
    oldchk: str = ""
    rwf: str = ""
    nprocshared: int = 4
    memory_gb: int = 8


@dataclass(frozen=True)
class TDOptions:
    enabled: bool = False
    nstates: int = 10
    root: int = 1
    spin: str = ""


@dataclass(frozen=True)
class SCFOptions:
    convergence: str = ""
    max_cycles: int = 128


@dataclass(frozen=True)
class ModRedundantBlock:
    lines: tuple[str, ...] = ()

    @classmethod
    def from_text(cls, text: str) -> "ModRedundantBlock":
        lines = tuple(line.rstrip() for line in text.splitlines() if line.strip())
        return cls(lines=lines)

    def as_text(self) -> str:
        return "\n".join(self.lines)


@dataclass(frozen=True)
class ConstraintOrScan:
    """Structured representation for simple Gaussian ModRedundant entries.

    ``atom_indices`` are stored as zero-based indices internally.  ``action`` is
    the Gaussian action token, for example ``F`` for freeze or ``S`` for scan.
    Unsupported lines can still be preserved in ``ModRedundantBlock``.
    """

    coordinate_type: str
    atom_indices: tuple[int, ...]
    action: str
    steps: int | None = None
    step_size: float | None = None

    @classmethod
    def parse(cls, line: str) -> "ConstraintOrScan | None":
        tokens = line.split()
        if len(tokens) < 3:
            return None
        coord_type = tokens[0].upper()
        arity = {"B": 2, "A": 3, "D": 4}.get(coord_type)
        if arity is None or len(tokens) < 1 + arity + 1:
            return None
        try:
            atom_indices = tuple(int(tok) - 1 for tok in tokens[1 : 1 + arity])
        except ValueError:
            return None
        action = tokens[1 + arity].upper()
        steps = None
        step_size = None
        if action == "S" and len(tokens) >= 1 + arity + 3:
            try:
                steps = int(tokens[2 + arity])
                step_size = float(tokens[3 + arity])
            except ValueError:
                return None
        return cls(coord_type, atom_indices, action, steps, step_size)

    def to_gaussian_line(self) -> str:
        parts = [self.coordinate_type.upper(), *(str(i + 1) for i in self.atom_indices), self.action.upper()]
        if self.action.upper() == "S":
            if self.steps is None or self.step_size is None:
                raise ValueError("Scan constraints require steps and step_size")
            parts.extend([str(self.steps), f"{self.step_size:g}"])
        return " ".join(parts)


@dataclass(frozen=True)
class GaussianOptions:
    method: str = "B3LYP"
    basis: str = "6-31G(d)"
    spin_restriction: str = ""
    dispersion: str = ""
    solvent_method: str = ""
    solvent: str = ""
    opt_option: str = ""
    freq_option: str = ""
    integral_grid: str = ""
    population: str = ""
    guess: str = ""
    td: TDOptions = field(default_factory=TDOptions)
    scf: SCFOptions = field(default_factory=SCFOptions)
    link0: Link0Options = field(default_factory=Link0Options)
    modredundant: ModRedundantBlock = field(default_factory=ModRedundantBlock)
    additional_input: tuple[str, ...] = ()
    extra_keywords: tuple[str, ...] = ()
    postprocess_formchk: bool = False
    postprocess_cube_requests: tuple[str, ...] = ()
    postprocess_mo_indices: tuple[int, ...] = ()
    irc_direction: str = "Forward"
    irc_maxpoints: int = 50


@dataclass(frozen=True)
class XtbOptions:
    method: str = "GFN2-xTB"
    solvent_method: str = ""
    solvent: str = ""
    opt_level: str = "normal"
    hessian_after_opt: bool = False
    parallel: int = 4
    accuracy: float = 1.0
    electronic_temperature: int = 300
    iterations: int = 250
    gradient: bool = False
    constraints: tuple[str, ...] = ()
    md_enabled: bool = False
    md_temperature: float = 300.0
    md_time_ps: float = 5.0
    md_timestep_fs: float = 1.0
    md_dump_fs: float = 50.0
    extra_flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class GrrmOptions:
    """GRRM17 input settings; atom numbers use GRRM's one-based convention."""

    job_type: str = "SC-AFIR"
    method: str = "B3LYP"
    basis: str = "6-31G(d)"
    route_suffix: str = ""
    route_text: str = ""
    gamma: float = 1000.0
    gamma_set: float | None = None
    # SC-AFIR and MC-AFIR always emit Add Interaction.  Conventional jobs
    # use this explicit switch when the user requests the same block.
    add_interaction_enabled: bool = False
    target_atoms: tuple[int, ...] = ()
    mc_part_numbers: tuple[int, ...] = ()
    mc_fragment_1: tuple[int, ...] = ()
    mc_fragment_2: tuple[int, ...] = ()
    interaction_fragments: tuple[tuple[int, ...], ...] = ()
    interaction_pairs: tuple[str, ...] = ()
    n_fault: int | None = 10
    n_sample: int | None = None
    sc_find_udc: bool = False
    no_bond_rearrange: bool = False
    max_path: int | None = None
    infile: str = ""
    external_link: str = ""
    gau_memory_mw: int | None = None
    gau_processors: int | None = None
    gaussian_input_bottom: tuple[str, ...] = ()
    # Canonical keyword/value pairs selected through Molevia's guided GRRM17
    # option editor.  Unknown or block-style syntax stays in extra_options.
    guided_options: tuple[tuple[str, str], ...] = ()
    verbatim_options: tuple[str, ...] = ()
    extra_options: tuple[str, ...] = ()
    external_atoms: tuple[int, ...] = ()
    frozen_atoms: tuple[int, ...] = ()
    product_coordinates: tuple[Coordinate, ...] = ()
    reactant_coordinates: tuple[Coordinate, ...] = ()


@dataclass(frozen=True)
class JobStep:
    job_type: JobType = JobType.OPTIMIZATION
    title_suffix: str = ""
    gaussian_options: GaussianOptions = field(default_factory=GaussianOptions)
    xtb_options: XtbOptions = field(default_factory=XtbOptions)
    psi4_options: Psi4Options = field(default_factory=Psi4Options)
    lammps_options: LammpsOptions = field(default_factory=LammpsOptions)
    grrm_options: GrrmOptions = field(default_factory=GrrmOptions)


@dataclass(frozen=True)
class CalculationInput:
    program: Program = Program.GAUSSIAN
    title: str = "molecule"
    charge: int = 0
    multiplicity: int = 1
    coordinates: tuple[Coordinate, ...] = ()
    steps: tuple[JobStep, ...] = field(default_factory=lambda: (JobStep(),))
    note: str = ""

    @property
    def first_step(self) -> JobStep:
        if not self.steps:
            return JobStep()
        return self.steps[0]

    def with_first_step(self, step: JobStep) -> "CalculationInput":
        steps = (step, *self.steps[1:]) if self.steps else (step,)
        return replace(self, steps=steps)


def sanitize_title(raw: str) -> str:
    raw = raw or "molecule"
    raw = re.sub(r"\.[A-Za-z0-9]+$", "", raw)
    safe = re.sub(r"[^0-9A-Za-z_\-]+", "_", raw).strip("_")
    return safe or "molecule"


def coordinates_from_atoms(atoms: Iterable[Atom]) -> tuple[Coordinate, ...]:
    return tuple(Coordinate.from_atom(atom) for atom in atoms)


def coordinates_from_molecule(molecule: Molecule | None) -> tuple[Coordinate, ...]:
    if molecule is None:
        return ()
    return coordinates_from_atoms(getattr(molecule, "atoms", []) or [])


def title_from_molecule(molecule: Molecule | None) -> str:
    if molecule is None:
        return "molecule"
    raw = getattr(molecule, "name", "") or getattr(molecule, "path", "") or "molecule"
    return sanitize_title(str(raw))


@dataclass(frozen=True)
class ValidationIssue:
    severity: IssueSeverity
    code: str
    message: str


@dataclass(frozen=True)
class ValidationResult:
    issues: tuple[ValidationIssue, ...] = ()

    @property
    def has_errors(self) -> bool:
        return any(issue.severity == IssueSeverity.ERROR for issue in self.issues)

    @property
    def warnings(self) -> tuple[ValidationIssue, ...]:
        return tuple(issue for issue in self.issues if issue.severity == IssueSeverity.WARNING)

    @property
    def errors(self) -> tuple[ValidationIssue, ...]:
        return tuple(issue for issue in self.issues if issue.severity == IssueSeverity.ERROR)

    def codes(self) -> tuple[str, ...]:
        return tuple(issue.code for issue in self.issues)

    def user_summary(self) -> str:
        return "\n".join(issue.message for issue in self.issues)


def validate_calculation_input(calc: CalculationInput) -> ValidationResult:
    issues: list[ValidationIssue] = []
    if calc.multiplicity < 1:
        issues.append(ValidationIssue(IssueSeverity.ERROR, "multiplicity", "スピン多重度は1以上である必要があります。"))
    if calc.program in {Program.GAUSSIAN, Program.GRRM17}:
        issues.extend(_validate_charge_multiplicity(calc))
    if not calc.coordinates:
        issues.append(ValidationIssue(IssueSeverity.WARNING, "coordinates.placeholder", "座標が空のため、プレビューにはC原子のダミー座標を使います。"))
    if not calc.steps:
        issues.append(ValidationIssue(IssueSeverity.ERROR, "job.steps", "少なくとも1つのジョブステップが必要です。"))
        return ValidationResult(tuple(issues))

    for index, step in enumerate(calc.steps, start=1):
        if calc.program == Program.GAUSSIAN:
            _validate_gaussian_step(calc, step, index, issues)
        elif calc.program == Program.XTB:
            x = step.xtb_options
            if x.parallel < 1:
                issues.append(ValidationIssue(IssueSeverity.ERROR, "xtb.parallel", f"ステップ{index}: xTB並列数は1以上です。"))
            if x.accuracy <= 0:
                issues.append(ValidationIssue(IssueSeverity.ERROR, "xtb.accuracy", f"ステップ{index}: xTB --acc は正の値にしてください。"))
        elif calc.program == Program.PSI4:
            p = step.psi4_options
            if not p.normalized_method():
                issues.append(ValidationIssue(IssueSeverity.ERROR, "psi4.method", f"ステップ{index}: PSI4 method が未指定です。"))
            if not p.normalized_basis():
                issues.append(ValidationIssue(IssueSeverity.ERROR, "psi4.basis", f"ステップ{index}: PSI4 basis が未指定です。"))
            if p.threads < 1:
                issues.append(ValidationIssue(IssueSeverity.ERROR, "psi4.threads", f"ステップ{index}: PSI4 threads は1以上です。"))
            if p.memory_gb < 1:
                issues.append(ValidationIssue(IssueSeverity.ERROR, "psi4.memory", f"ステップ{index}: PSI4 memory は1 GB以上です。"))
        elif calc.program == Program.LAMMPS:
            l = step.lammps_options
            if l.timestep <= 0:
                issues.append(ValidationIssue(IssueSeverity.ERROR, "lammps.timestep", f"ステップ{index}: LAMMPS timestep は正の値にしてください。"))
            if l.thermo < 1:
                issues.append(ValidationIssue(IssueSeverity.ERROR, "lammps.thermo", f"ステップ{index}: LAMMPS thermo間隔は1以上です。"))
            if l.run_steps < 0:
                issues.append(ValidationIssue(IssueSeverity.ERROR, "lammps.run_steps", f"ステップ{index}: LAMMPS run steps は0以上です。"))
            if l.requires_coeff_review:
                issues.append(ValidationIssue(IssueSeverity.WARNING, "lammps.coeff.review", f"ステップ{index}: LAMMPS force-field係数は自動割当ではありません。生成後にpair_coeff等を確認してください。"))
        elif calc.program == Program.GRRM17:
            _validate_grrm_step(calc, step, index, issues)
    return ValidationResult(tuple(issues))


def _validate_charge_multiplicity(calc: CalculationInput) -> list[ValidationIssue]:
    """Return Gaussian charge/multiplicity consistency issues.

    The parity rule is intentionally conservative and GUI-friendly: the number
    of electrons and ``multiplicity - 1`` must have the same parity.  This
    catches the common singlet/doublet mistake without requiring a full bonding
    or radical model.
    """

    issues: list[ValidationIssue] = []
    electron_count = 0
    unknown_symbols: list[str] = []
    for coord in calc.coordinates:
        symbol = str(coord.symbol or "").strip()
        z = int(SYMBOL_TO_ATOMIC_NUMBER.get(symbol, 0))
        if z <= 0:
            unknown_symbols.append(symbol or "?")
            continue
        electron_count += z
    if unknown_symbols:
        unique = ", ".join(sorted(set(unknown_symbols)))
        issues.append(ValidationIssue(IssueSeverity.WARNING, "charge_multiplicity.unknown_element", f"電子数検証で未知元素を無視しました: {unique}"))
        return issues
    if electron_count <= 0:
        return issues
    electron_count -= int(calc.charge)
    if electron_count < 0:
        issues.append(ValidationIssue(IssueSeverity.ERROR, "charge_multiplicity.electron_count", "総電子数が負になります。電荷を確認してください。"))
        return issues
    unpaired_parity = int(calc.multiplicity) - 1
    if unpaired_parity < 0:
        return issues
    if unpaired_parity > electron_count:
        issues.append(ValidationIssue(IssueSeverity.ERROR, "charge_multiplicity.too_high", "スピン多重度が総電子数に対して大きすぎます。"))
    if (electron_count - unpaired_parity) % 2 != 0:
        issues.append(ValidationIssue(IssueSeverity.ERROR, "charge_multiplicity.parity", f"総電子数 {electron_count} とスピン多重度 {calc.multiplicity} の偶奇が一致しません。"))
    return issues


def _validate_gaussian_step(calc: CalculationInput, step: JobStep, index: int, issues: list[ValidationIssue]) -> None:
    g = step.gaussian_options
    method = g.method.strip()
    basis = g.basis.strip()
    if method in {"", "未指定", "ユーザー定義"}:
        issues.append(ValidationIssue(IssueSeverity.WARNING, "gaussian.method.missing", f"ステップ{index}: Gaussian method が未指定です。"))
    if basis in {"", "未指定"} and not _is_gaussian_semiempirical(g.method):
        issues.append(ValidationIssue(IssueSeverity.WARNING, "gaussian.basis.missing", f"ステップ{index}: 基底関数が未指定です。"))
    if basis == "ユーザー定義" and not g.additional_input:
        issues.append(ValidationIssue(IssueSeverity.WARNING, "gaussian.basis.gen_missing", f"ステップ{index}: Gen basisを選択していますが、座標後追加入力が空です。"))

    opt_jobs = {JobType.OPTIMIZATION, JobType.OPT_FREQ, JobType.SCAN}
    freq_jobs = {JobType.FREQUENCY, JobType.OPT_FREQ}
    modred_jobs = {JobType.OPTIMIZATION, JobType.OPT_FREQ, JobType.SCAN}
    if step.job_type not in opt_jobs and g.opt_option.strip() not in {"", "デフォルト"}:
        issues.append(ValidationIssue(IssueSeverity.WARNING, "gaussian.opt_option.unused", f"ステップ{index}: このジョブタイプではOptオプションはrouteに反映されません。"))
    if step.job_type not in freq_jobs and g.freq_option.strip() not in {"", "デフォルト"}:
        issues.append(ValidationIssue(IssueSeverity.WARNING, "gaussian.freq_option.unused", f"ステップ{index}: このジョブタイプではFreqオプションはrouteに反映されません。"))
    if step.job_type not in modred_jobs and g.modredundant.lines:
        issues.append(ValidationIssue(IssueSeverity.WARNING, "gaussian.modredundant.unused", f"ステップ{index}: このジョブタイプではModRedundant行は通常使われません。"))

    if step.job_type == JobType.IRC and not g.irc_direction:
        issues.append(ValidationIssue(IssueSeverity.ERROR, "irc.direction", f"ステップ{index}: IRC方向が未指定です。"))
    if step.job_type == JobType.TD or g.td.enabled:
        if g.td.nstates < 1:
            issues.append(ValidationIssue(IssueSeverity.ERROR, "td.nstates", f"ステップ{index}: TD状態数は1以上にしてください。"))
        if g.td.root < 1:
            issues.append(ValidationIssue(IssueSeverity.ERROR, "td.root", f"ステップ{index}: TD Rootは1以上にしてください。"))
        elif g.td.root > g.td.nstates:
            issues.append(ValidationIssue(IssueSeverity.ERROR, "td.root", f"ステップ{index}: TD RootはTD状態数以下にしてください。"))
    if step.job_type == JobType.NMR and not basis and not _is_gaussian_semiempirical(g.method):
        issues.append(ValidationIssue(IssueSeverity.WARNING, "gaussian.nmr.basis.missing", f"ステップ{index}: NMRでは基底関数の指定を推奨します。"))
    if step.job_type == JobType.SCAN and not g.modredundant.lines:
        issues.append(ValidationIssue(IssueSeverity.WARNING, "gaussian.scan.modredundant.missing", f"ステップ{index}: ScanジョブですがModRedundantのscan行が未指定です。"))
    for line in g.modredundant.lines:
        if line.strip() and ConstraintOrScan.parse(line) is None:
            issues.append(ValidationIssue(IssueSeverity.INFO, "modredundant.raw", f"ステップ{index}: ModRedundant行はraw textとして保存します: {line}"))

def _is_gaussian_semiempirical(method: str) -> bool:
    method = method.strip().upper()
    return method in {"AM1", "PM3", "PM6", "PM7", "HF-3C", "PBEH-3C", "B97-3C"}


def _validate_grrm_atoms(values: Sequence[int], label: str, atom_count: int, step_index: int, issues: list[ValidationIssue]) -> None:
    numbers = tuple(int(value) for value in values)
    if len(set(numbers)) != len(numbers):
        issues.append(ValidationIssue(IssueSeverity.ERROR, f"grrm.{label}.duplicate", f"ステップ{step_index}: {label} に重複した原子番号があります。"))
    invalid = [value for value in numbers if value < 1 or value > atom_count]
    if invalid:
        issues.append(ValidationIssue(IssueSeverity.ERROR, f"grrm.{label}.range", f"ステップ{step_index}: {label} の原子番号が範囲外です。"))


def _validate_grrm_step(calc: CalculationInput, step: JobStep, index: int, issues: list[ValidationIssue]) -> None:
    options = step.grrm_options
    job = options.job_type.strip().upper()
    # The selector offers Molevia's guided subset, but GRRM accepts further
    # job names.  Keep a manually entered header lossless and let the user add
    # its program-specific syntax through raw options instead of rejecting it.
    if not job:
        issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.job_type", f"ステップ{index}: GRRM17ジョブ種別を指定してください。"))
    if not options.method.strip() or not options.basis.strip():
        issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.level", f"ステップ{index}: GRRM17の計算メソッドと基底関数を指定してください。"))
    atom_count = len(calc.coordinates)
    _validate_grrm_atoms(options.target_atoms, "target", atom_count, index, issues)
    _validate_grrm_atoms(options.external_atoms, "external_atoms", atom_count, index, issues)
    _validate_grrm_atoms(options.frozen_atoms, "frozen_atoms", atom_count, index, issues)
    from molecule_editor.core.grrm17_options import grrm17_option_spec, normalize_grrm17_option
    seen_options: set[str] = set()
    for keyword, value in options.guided_options:
        spec = grrm17_option_spec(keyword)
        if spec is None:
            issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.option.unknown", f"ステップ{index}: 未対応のガイド付きGRRM optionです: {keyword}"))
            continue
        if not spec.supports(job):
            issues.append(ValidationIssue(IssueSeverity.WARNING, "grrm.option.job", f"ステップ{index}: {spec.keyword} は {options.job_type} 用ではありません。"))
        if normalize_grrm17_option(keyword, value) is None:
            issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.option.value", f"ステップ{index}: {spec.keyword} の値が不正です。"))
        marker = spec.keyword.casefold()
        if marker in seen_options:
            issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.option.duplicate", f"ステップ{index}: {spec.keyword} が重複しています。"))
        seen_options.add(marker)
    if (job.startswith("SC-AFIR") or job == "MC-AFIR") and options.gamma <= 0:
        issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.gamma", f"ステップ{index}: AFIRのGAMMAは正の値にしてください。"))
    if options.gamma_set is not None and options.gamma_set <= 0:
        issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.gamma_set", f"ステップ{index}: GAMMA set値は正の値にしてください。"))
    if options.target_atoms and job != "SC-AFIR":
        issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.target.job", f"ステップ{index}: Target原子はSC-AFIRでのみ指定できます。"))
    fragments = options.interaction_fragments or tuple(fragment for fragment in (options.mc_fragment_1, options.mc_fragment_2) if fragment)
    fragment_atoms: dict[int, int] = {}
    for fragment_index, fragment in enumerate(fragments, 1):
        _validate_grrm_atoms(fragment, f"fragment_{fragment_index}", atom_count, index, issues)
        for atom_number in fragment:
            previous = fragment_atoms.setdefault(atom_number, fragment_index)
            if previous != fragment_index:
                issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.fragment.overlap", f"ステップ{index}: Atom {atom_number} はFragment {previous}と{fragment_index}に重複して指定されています。"))
    if job == "SC-AFIR" and fragments:
        issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.fragment.job", f"ステップ{index}: Fragm指定はSC-AFIR以外のジョブで使用してください。"))
    for pair in options.interaction_pairs:
        if not re.fullmatch(r"\s*\d+\s+\d+(?:\s+-)?\s*", pair):
            issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.interaction_pair", f"ステップ{index}: Add Interactionの力ペアは '1 2' または '1 2 -' 形式で指定してください。"))
    if job == "MC-AFIR":
        if (options.n_fault is None) == (options.n_sample is None):
            issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.mc.stopping", f"ステップ{index}: MC-AFIRではNFaultまたはNSampleのどちらか一方を指定してください。"))
        if len(options.mc_part_numbers) != atom_count or any(value < 1 for value in options.mc_part_numbers) or len(set(options.mc_part_numbers)) < 2:
            issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.mc.parts", f"ステップ{index}: MC-AFIRでは全原子に少なくとも2つのpart番号を割り当ててください。"))
        if len(fragments) < 2:
            issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.fragments.missing", f"ステップ{index}: MC-AFIRでは少なくとも2つのFragmentを指定してください。"))
    if job in {"DS-AFIR", "2PSHS", "SCW"}:
        reactant = options.reactant_coordinates
        if len(reactant) != atom_count or not reactant:
            issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.ds.reactant_count", f"ステップ{index}: {job}には初期構造と同じ原子数のReactant座標が必要です。"))
        elif any(left.symbol != right.symbol for left, right in zip(calc.coordinates, reactant)):
            issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.ds.reactant_symbols", f"ステップ{index}: {job}のReactant座標の元素順序が初期構造と一致しません。"))
    if options.product_coordinates:
        product = options.product_coordinates
        if job != "FREQ" and not job.startswith("SC-AFIR"):
            issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.product.job", f"ステップ{index}: Product座標はFREQまたはSC-AFIRで指定できます。"))
        if len(product) != atom_count:
            issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.product.count", f"ステップ{index}: Product座標は初期構造と同じ原子数で指定してください。"))
        elif any(left.symbol != right.symbol for left, right in zip(calc.coordinates, product)):
            issues.append(ValidationIssue(IssueSeverity.ERROR, "grrm.product.symbols", f"ステップ{index}: Product座標の元素順序が初期構造と一致しません。"))
