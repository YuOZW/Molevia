from __future__ import annotations

"""Reusable calculation templates and project-level calculation defaults.

This module intentionally stays Qt-free.  Dialogs use the JSON-friendly
``settings`` mapping to initialize controls, while tests and command-line tools
can reconstruct a ``CalculationInput`` when they need a concrete input model.
"""

from dataclasses import asdict, dataclass, field
from enum import Enum
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from molecule_editor.core.calculation_input import (
    CalculationInput,
    Coordinate,
    GaussianOptions,
    GrrmOptions,
    JobStep,
    JobType,
    Link0Options,
    ModRedundantBlock,
    Program,
    SCFOptions,
    TDOptions,
)

TEMPLATE_SCHEMA_VERSION = 1
PROJECT_CALCULATION_CONDITIONS_FILENAME = "calculation_conditions.json"
DEFAULT_TEMPLATE_FILENAME = "default_calculation_template.json"


@dataclass(frozen=True)
class CalculationTemplate:
    template_id: str
    name: str
    description: str
    category: str
    program: str
    settings: dict[str, Any] = field(default_factory=dict)
    workflow_steps: tuple[dict[str, Any], ...] = ()
    is_builtin: bool = False
    schema_version: int = TEMPLATE_SCHEMA_VERSION

    def summary(self) -> str:
        workflow = f"; workflow steps={len(self.workflow_steps)}" if self.workflow_steps else ""
        return f"{self.name} ({self.program}, {self.category}){workflow}"


def _json_ready(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(k): _json_ready(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_ready(v) for v in value]
    return value


def _settings_from_calculation_input(calc: CalculationInput, *, include_coordinates: bool = False) -> dict[str, Any]:
    data = _json_ready(asdict(calc))
    if not include_coordinates:
        data["coordinates"] = []
        data["title"] = "molecule"
    return data


def template_from_calculation_input(
    calc: CalculationInput,
    *,
    template_id: str,
    name: str,
    description: str = "",
    category: str = "user",
    include_coordinates: bool = False,
    workflow_steps: Iterable[Mapping[str, Any]] = (),
    is_builtin: bool = False,
) -> CalculationTemplate:
    return CalculationTemplate(
        template_id=str(template_id),
        name=str(name),
        description=str(description),
        category=str(category),
        program=calc.program.value,
        settings=_settings_from_calculation_input(calc, include_coordinates=include_coordinates),
        workflow_steps=tuple({str(k): _json_ready(v) for k, v in dict(step).items()} for step in workflow_steps),
        is_builtin=bool(is_builtin),
    )


def _coord_from_mapping(data: Mapping[str, Any]) -> Coordinate:
    return Coordinate(str(data.get("symbol", "C")), float(data.get("x", 0.0)), float(data.get("y", 0.0)), float(data.get("z", 0.0)))


def _program(value: Any) -> Program:
    text = value.value if isinstance(value, Program) else str(value or Program.GAUSSIAN.value)
    for program in Program:
        if text == program.value or text.upper() == program.name:
            return program
    return Program.GAUSSIAN


def _job_type(value: Any) -> JobType:
    text = value.value if isinstance(value, JobType) else str(value or JobType.OPTIMIZATION.value)
    for job_type in JobType:
        if text == job_type.value or text.upper() == job_type.name:
            return job_type
    return JobType.OPTIMIZATION


def _link0(data: Mapping[str, Any] | None) -> Link0Options:
    data = data or {}
    return Link0Options(
        chk=str(data.get("chk", "")),
        oldchk=str(data.get("oldchk", "")),
        rwf=str(data.get("rwf", "")),
        nprocshared=int(data.get("nprocshared", 4)),
        memory_gb=int(data.get("memory_gb", 8)),
    )


def _td(data: Mapping[str, Any] | None) -> TDOptions:
    data = data or {}
    return TDOptions(
        enabled=bool(data.get("enabled", False)),
        nstates=int(data.get("nstates", 10)),
        root=int(data.get("root", 1)),
        spin=str(data.get("spin", "")),
    )


def _scf(data: Mapping[str, Any] | None) -> SCFOptions:
    data = data or {}
    return SCFOptions(convergence=str(data.get("convergence", "")), max_cycles=int(data.get("max_cycles", 128)))


def _modredundant(data: Mapping[str, Any] | None) -> ModRedundantBlock:
    data = data or {}
    return ModRedundantBlock(lines=tuple(str(line) for line in (data.get("lines", ()) or ())))


def _gaussian_options(data: Mapping[str, Any] | None) -> GaussianOptions:
    data = data or {}
    return GaussianOptions(
        method=str(data.get("method", "B3LYP")),
        basis=str(data.get("basis", "6-31G(d)")),
        spin_restriction=str(data.get("spin_restriction", "")),
        dispersion=str(data.get("dispersion", "")),
        solvent_method=str(data.get("solvent_method", "")),
        solvent=str(data.get("solvent", "")),
        opt_option=str(data.get("opt_option", "")),
        freq_option=str(data.get("freq_option", "")),
        integral_grid=str(data.get("integral_grid", "")),
        population=str(data.get("population", "")),
        guess=str(data.get("guess", "")),
        td=_td(data.get("td") if isinstance(data.get("td"), Mapping) else None),
        scf=_scf(data.get("scf") if isinstance(data.get("scf"), Mapping) else None),
        link0=_link0(data.get("link0") if isinstance(data.get("link0"), Mapping) else None),
        modredundant=_modredundant(data.get("modredundant") if isinstance(data.get("modredundant"), Mapping) else None),
        additional_input=tuple(str(line) for line in (data.get("additional_input", ()) or ())),
        extra_keywords=tuple(str(line) for line in (data.get("extra_keywords", ()) or ())),
        postprocess_formchk=bool(data.get("postprocess_formchk", False)),
        postprocess_cube_requests=tuple(str(line) for line in (data.get("postprocess_cube_requests", ()) or ())),
        postprocess_mo_indices=tuple(int(i) for i in (data.get("postprocess_mo_indices", ()) or ())),
        irc_direction=str(data.get("irc_direction", "Forward")),
        irc_maxpoints=int(data.get("irc_maxpoints", 50)),
    )


def _grrm_coordinates(data: Iterable[Mapping[str, Any]] | None) -> tuple[Coordinate, ...]:
    return tuple(_coord_from_mapping(item) for item in (data or ()) if isinstance(item, Mapping))


def _grrm_options(data: Mapping[str, Any] | None) -> GrrmOptions:
    data = data or {}
    integer_tuple = lambda name: tuple(int(value) for value in (data.get(name, ()) or ()))
    fragments = tuple(tuple(int(atom) for atom in fragment) for fragment in (data.get("interaction_fragments", ()) or ()) if isinstance(fragment, (list, tuple)))
    return GrrmOptions(
        job_type=str(data.get("job_type", "SC-AFIR")),
        method=str(data.get("method", "B3LYP")),
        basis=str(data.get("basis", "6-31G(d)")),
        route_suffix=str(data.get("route_suffix", "")),
        route_text=str(data.get("route_text", "")),
        gamma=float(data.get("gamma", 1000.0)),
        gamma_set=None if data.get("gamma_set") is None else float(data.get("gamma_set")),
        add_interaction_enabled=bool(data.get("add_interaction_enabled", False)),
        target_atoms=integer_tuple("target_atoms"),
        mc_part_numbers=integer_tuple("mc_part_numbers"),
        mc_fragment_1=integer_tuple("mc_fragment_1"),
        mc_fragment_2=integer_tuple("mc_fragment_2"),
        interaction_fragments=fragments,
        interaction_pairs=tuple(str(value) for value in (data.get("interaction_pairs", ()) or ())),
        n_fault=None if data.get("n_fault") is None else int(data.get("n_fault")),
        n_sample=None if data.get("n_sample") is None else int(data.get("n_sample")),
        sc_find_udc=bool(data.get("sc_find_udc", False)),
        no_bond_rearrange=bool(data.get("no_bond_rearrange", False)),
        max_path=None if data.get("max_path") is None else int(data.get("max_path")),
        infile=str(data.get("infile", "")),
        external_link=str(data.get("external_link", "")),
        gau_memory_mw=None if data.get("gau_memory_mw") is None else int(data.get("gau_memory_mw")),
        gau_processors=None if data.get("gau_processors") is None else int(data.get("gau_processors")),
        gaussian_input_bottom=tuple(str(value) for value in (data.get("gaussian_input_bottom", ()) or ())),
        guided_options=tuple((str(value[0]), str(value[1])) for value in (data.get("guided_options", ()) or ()) if isinstance(value, (list, tuple)) and len(value) == 2),
        verbatim_options=tuple(str(value) for value in (data.get("verbatim_options", ()) or ())),
        extra_options=tuple(str(value) for value in (data.get("extra_options", ()) or ())),
        external_atoms=integer_tuple("external_atoms"),
        frozen_atoms=integer_tuple("frozen_atoms"),
        product_coordinates=_grrm_coordinates(data.get("product_coordinates")),
        reactant_coordinates=_grrm_coordinates(data.get("reactant_coordinates")),
    )


def _job_step(data: Mapping[str, Any] | None) -> JobStep:
    data = data or {}
    return JobStep(
        job_type=_job_type(data.get("job_type", JobType.OPTIMIZATION.value)),
        title_suffix=str(data.get("title_suffix", "")),
        gaussian_options=_gaussian_options(data.get("gaussian_options") if isinstance(data.get("gaussian_options"), Mapping) else None),
        grrm_options=_grrm_options(data.get("grrm_options") if isinstance(data.get("grrm_options"), Mapping) else None),
    )


def calculation_input_from_settings(
    settings: Mapping[str, Any],
    *,
    coordinates: Iterable[Coordinate] | None = None,
    title: str | None = None,
    charge: int | None = None,
    multiplicity: int | None = None,
) -> CalculationInput:
    stored_coords = tuple(_coord_from_mapping(item) for item in (settings.get("coordinates", ()) or ()) if isinstance(item, Mapping))
    steps = tuple(_job_step(item) for item in (settings.get("steps", ()) or ()) if isinstance(item, Mapping)) or (JobStep(),)
    return CalculationInput(
        program=_program(settings.get("program", Program.GAUSSIAN.value)),
        title=str(title if title is not None else settings.get("title", "molecule") or "molecule"),
        charge=int(charge if charge is not None else settings.get("charge", 0)),
        multiplicity=int(multiplicity if multiplicity is not None else settings.get("multiplicity", 1)),
        coordinates=tuple(coordinates) if coordinates is not None else stored_coords,
        steps=steps,
        note=str(settings.get("note", "")),
    )


def calculation_input_from_template(
    template: CalculationTemplate,
    *,
    coordinates: Iterable[Coordinate] | None = None,
    title: str | None = None,
    charge: int | None = None,
    multiplicity: int | None = None,
) -> CalculationInput:
    return calculation_input_from_settings(
        template.settings,
        coordinates=coordinates,
        title=title,
        charge=charge,
        multiplicity=multiplicity,
    )


def _gaussian_calc(job_type: JobType, *, method: str, basis: str, options: GaussianOptions | None = None) -> CalculationInput:
    g = options or GaussianOptions(method=method, basis=basis)
    if options is None:
        g = GaussianOptions(method=method, basis=basis)
    return CalculationInput(program=Program.GAUSSIAN, steps=(JobStep(job_type=job_type, gaussian_options=g),))


def built_in_calculation_templates() -> dict[str, CalculationTemplate]:
    templates = [
        template_from_calculation_input(
            _gaussian_calc(JobType.OPTIMIZATION, method="B3LYP", basis="6-31G(d)"),
            template_id="gaussian_b3lyp_631gd_opt",
            name="B3LYP/6-31G(d) Opt",
            description="軽量なGaussian構造最適化テンプレート。",
            category="Gaussian",
            is_builtin=True,
        ),
        template_from_calculation_input(
            _gaussian_calc(JobType.OPT_FREQ, method="wB97X-D", basis="def2SVP"),
            template_id="gaussian_wb97xd_def2svp_opt_freq",
            name="wB97X-D/def2SVP Opt+Freq",
            description="分散補正DFTによるOpt+Freqテンプレート。",
            category="Gaussian",
            is_builtin=True,
        ),
        template_from_calculation_input(
            _gaussian_calc(JobType.TD, method="B3LYP", basis="def2-SVP", options=GaussianOptions(method="B3LYP", basis="def2-SVP", td=TDOptions(enabled=True, nstates=10, root=1, spin="Singlets"))),
            template_id="gaussian_tddft",
            name="TDDFT",
            description="TDDFT励起状態計算テンプレート。",
            category="Gaussian",
            is_builtin=True,
        ),
        template_from_calculation_input(
            _gaussian_calc(JobType.NMR, method="B3LYP", basis="6-31G(d)", options=GaussianOptions(method="B3LYP", basis="6-31G(d)", extra_keywords=("GIAO",))),
            template_id="gaussian_nmr",
            name="NMR",
            description="Gaussian NMR/GIAO計算テンプレート。",
            category="Gaussian",
            is_builtin=True,
        ),
        template_from_calculation_input(
            _gaussian_calc(JobType.IRC, method="B3LYP", basis="6-31G(d)", options=GaussianOptions(method="B3LYP", basis="6-31G(d)", irc_direction="Forward", irc_maxpoints=50)),
            template_id="gaussian_irc",
            name="IRC",
            description="Gaussian IRC計算テンプレート。",
            category="Gaussian",
            is_builtin=True,
        ),
        template_from_calculation_input(
            _gaussian_calc(JobType.SCAN, method="B3LYP", basis="6-31G(d)", options=GaussianOptions(method="B3LYP", basis="6-31G(d)", modredundant=ModRedundantBlock.from_text("B 1 2 S 20 0.05"))),
            template_id="gaussian_relaxed_scan",
            name="緩和スキャン",
            description="結合距離の仮スキャン条件を含むGaussian緩和スキャンテンプレート。",
            category="Gaussian",
            is_builtin=True,
        ),
        template_from_calculation_input(
            _gaussian_calc(JobType.OPTIMIZATION, method="wB97X-D", basis="def2SVP"),
            template_id="xtb_preopt_gaussian_refine",
            name="xTB前最適化 → Gaussian精密化",
            description="xTBで前最適化し、GaussianのDFT計算で精密化するワークフローテンプレート。",
            category="Workflow",
            workflow_steps=(
                {"program": "xTB", "job_type": "optimization", "method": "GFN2-xTB"},
                {"program": "Gaussian", "job_type": "optimization", "method": "wB97X-D", "basis": "def2SVP"},
            ),
            is_builtin=True,
        ),
    ]
    return {template.template_id: template for template in templates}


def _template_to_mapping(template: CalculationTemplate) -> dict[str, Any]:
    return _json_ready(asdict(template))


def _template_from_mapping(data: Mapping[str, Any]) -> CalculationTemplate:
    version = int(data.get("schema_version", TEMPLATE_SCHEMA_VERSION))
    if version != TEMPLATE_SCHEMA_VERSION:
        raise ValueError(f"Unsupported calculation template schema version: {version}")
    return CalculationTemplate(
        template_id=str(data.get("template_id", data.get("id", data.get("name", "template")))),
        name=str(data.get("name", "template")),
        description=str(data.get("description", "")),
        category=str(data.get("category", "user")),
        program=str(data.get("program", "Gaussian")),
        settings=dict(data.get("settings", {})),
        workflow_steps=tuple(dict(step) for step in (data.get("workflow_steps", ()) or ())),
        is_builtin=bool(data.get("is_builtin", False)),
        schema_version=version,
    )


def save_user_calculation_templates(templates: Iterable[CalculationTemplate], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "schema_version": TEMPLATE_SCHEMA_VERSION,
        "templates": [_template_to_mapping(template) for template in templates],
    }
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def load_user_calculation_templates(path: str | Path) -> list[CalculationTemplate]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    version = int(data.get("schema_version", 0))
    if version != TEMPLATE_SCHEMA_VERSION:
        raise ValueError(f"Unsupported calculation template library schema version: {version}")
    return [_template_from_mapping(item) for item in data.get("templates", [])]


def save_default_template_id(template_id: str, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema_version": TEMPLATE_SCHEMA_VERSION, "default_template_id": str(template_id)}, indent=2) + "\n", encoding="utf-8")
    return path


def load_default_template_id(path: str | Path) -> str:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if int(data.get("schema_version", 0)) != TEMPLATE_SCHEMA_VERSION:
        raise ValueError("Unsupported default template schema version")
    return str(data.get("default_template_id", ""))


def save_project_calculation_conditions(calc: CalculationInput, project_dir_or_path: str | Path) -> Path:
    path = Path(project_dir_or_path)
    if path.suffix.lower() != ".json":
        path = path / PROJECT_CALCULATION_CONDITIONS_FILENAME
    template = template_from_calculation_input(calc, template_id="project_default", name="Project calculation conditions", category="project")
    return save_user_calculation_templates([template], path)


def load_project_calculation_conditions(project_dir_or_path: str | Path) -> CalculationTemplate:
    path = Path(project_dir_or_path)
    if path.suffix.lower() != ".json":
        path = path / PROJECT_CALCULATION_CONDITIONS_FILENAME
    templates = load_user_calculation_templates(path)
    if not templates:
        raise ValueError("Project calculation conditions file does not contain a template")
    return templates[0]


@dataclass
class CalculationTemplateLibrary:
    builtin_templates: dict[str, CalculationTemplate] = field(default_factory=built_in_calculation_templates)
    user_templates: dict[str, CalculationTemplate] = field(default_factory=dict)
    default_template_id: str = ""

    @classmethod
    def with_builtin(cls, *, default_template_id: str = "") -> "CalculationTemplateLibrary":
        return cls(default_template_id=default_template_id)

    def all_templates(self) -> dict[str, CalculationTemplate]:
        merged = dict(self.builtin_templates)
        merged.update(self.user_templates)
        return merged

    def get(self, template_id: str) -> CalculationTemplate:
        templates = self.all_templates()
        if template_id not in templates:
            raise KeyError(f"Unknown calculation template: {template_id}")
        return templates[template_id]

    def add_user_template(self, template: CalculationTemplate) -> None:
        self.user_templates[template.template_id] = template

    def load_user_templates(self, path: str | Path) -> list[CalculationTemplate]:
        templates = load_user_calculation_templates(path)
        for template in templates:
            self.add_user_template(template)
        return templates

    def save_user_templates(self, path: str | Path) -> Path:
        return save_user_calculation_templates(self.user_templates.values(), path)

    def get_default_template(self) -> CalculationTemplate:
        template_id = self.default_template_id or "gaussian_b3lyp_631gd_opt"
        return self.get(template_id)

    def set_default_template_id(self, template_id: str) -> None:
        self.get(template_id)
        self.default_template_id = template_id
