from __future__ import annotations

"""xTB input/command writer backed by calculation_input dataclasses."""

from pathlib import Path
import shlex

from molecule_editor.core.calculation_input import CalculationInput, JobType, Program, validate_calculation_input


def xtb_method_args(method: str) -> list[str]:
    mapping = {
        "GFN2-xTB": ["--gfn", "2"],
        "GFN1-xTB": ["--gfn", "1"],
        "GFN0-xTB": ["--gfn", "0"],
        "GFN-FF": ["--gfnff"],
    }
    if method == "ユーザー定義" or not method.strip():
        return ["--gfn", "2"]
    return mapping.get(method.strip(), shlex.split(method.strip()))


def xtb_job_args(job_type: JobType, *, opt_level: str = "normal", hessian_after_opt: bool = False) -> list[str]:
    opt_level = opt_level or "normal"
    if job_type == JobType.ENERGY:
        return ["--sp"]
    if job_type == JobType.OPTIMIZATION:
        args = ["--opt", opt_level]
        if hessian_after_opt:
            args.append("--hess")
        return args
    if job_type == JobType.FREQUENCY:
        return ["--hess"]
    if job_type == JobType.OPT_FREQ:
        return ["--opt", opt_level, "--hess"]
    return ["--opt", opt_level]


def xtb_solvent_args(method: str, solvent: str) -> list[str]:
    method = method.strip()
    solvent = solvent.strip()
    if method in {"", "なし"} or solvent in {"", "なし"}:
        return []
    if method == "ALPB":
        return ["--alpb", solvent]
    return ["--gbsa", solvent]


def xtb_run_args(calc: CalculationInput, *, xyz_name: str | None = None, include_xyz: bool = True, input_name: str | None = None) -> list[str]:
    if calc.program != Program.XTB:
        raise ValueError("xtb_run_args requires program=xTB")
    result = validate_calculation_input(calc)
    if result.has_errors:
        raise ValueError(result.user_summary())
    step = calc.first_step
    options = step.xtb_options
    args: list[str] = []
    if include_xyz:
        args.append(xyz_name or f"{calc.title}.xyz")
    args.extend(xtb_method_args(options.method))
    args.extend(["--chrg", str(int(calc.charge))])
    args.extend(["--uhf", str(max(0, int(calc.multiplicity) - 1))])
    args.extend(xtb_job_args(step.job_type, opt_level=options.opt_level, hessian_after_opt=options.hessian_after_opt))
    args.extend(xtb_solvent_args(options.solvent_method, options.solvent))
    args.extend(["--parallel", str(int(options.parallel))])
    args.extend(["--acc", f"{float(options.accuracy):g}"])
    args.extend(["--etemp", str(int(options.electronic_temperature))])
    args.extend(["--iterations", str(int(options.iterations))])
    if options.gradient:
        args.append("--grad")
    if options.md_enabled:
        args.extend(["--md", "--temp", f"{float(options.md_temperature):g}", "--time", f"{float(options.md_time_ps):g}", "--step", f"{float(options.md_timestep_fs):g}", "--dump", f"{float(options.md_dump_fs):g}"])
    if input_name or options.constraints:
        args.extend(["--input", input_name or f"{calc.title}.xcontrol"])
    for flag in options.extra_flags:
        if flag.strip():
            args.extend(shlex.split(flag))
    return args


def xtb_command_line(calc: CalculationInput, *, xyz_name: str | None = None, executable: str = "xtb", input_name: str | None = None) -> str:
    args = [executable, *xtb_run_args(calc, xyz_name=xyz_name, include_xyz=True, input_name=input_name)]
    return " ".join(shlex.quote(str(arg)) for arg in args if str(arg).strip())


def xyz_text(calc: CalculationInput) -> str:
    coords = calc.coordinates
    lines = [str(len(coords)), calc.title]
    if coords:
        lines.extend(coord.xyz_line() for coord in coords)
    return "\n".join(lines) + "\n"


def xtb_control_text(calc: CalculationInput) -> str:
    options = calc.first_step.xtb_options
    lines: list[str] = []
    constraint_lines = [line.strip() for line in options.constraints if line.strip()]
    if constraint_lines:
        lines.append("$constrain")
        lines.extend(constraint_lines)
        lines.append("$end")
    return "\n".join(lines) + ("\n" if lines else "")


def xtb_preview_text(calc: CalculationInput, *, xyz_name: str | None = None) -> str:
    xyz_name = xyz_name or f"{calc.title}.xyz"
    control_name = f"{calc.title}.xcontrol" if calc.first_step.xtb_options.constraints else None
    lines = ["# xTB setup preview", f"# Command: {xtb_command_line(calc, xyz_name=xyz_name, input_name=control_name)}", "", f"# {xyz_name}"]
    lines.extend(xyz_text(calc).rstrip().splitlines())
    control = xtb_control_text(calc).strip()
    if control:
        lines.extend(["", f"# {control_name}", control])
    return "\n".join(lines) + "\n"


def write_xtb_input(calc: CalculationInput, xyz_path: str | Path, *, command_path: str | Path | None = None, control_path: str | Path | None = None) -> list[Path]:
    xyz_path = Path(xyz_path)
    xyz_path.parent.mkdir(parents=True, exist_ok=True)
    xyz_path.write_text(xyz_text(calc), encoding="utf-8")
    paths = [xyz_path]
    input_name = None
    control = xtb_control_text(calc)
    if control:
        control_path = Path(control_path) if control_path is not None else xyz_path.with_suffix(".xcontrol")
        control_path.write_text(control, encoding="utf-8")
        paths.append(control_path)
        input_name = control_path.name
    if command_path is not None:
        command_path = Path(command_path)
    else:
        command_path = xyz_path.with_suffix(".xtb_command.txt")
    command_path.write_text(xtb_command_line(calc, xyz_name=xyz_path.name, input_name=input_name) + "\n", encoding="utf-8")
    paths.append(command_path)
    return paths
