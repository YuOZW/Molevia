from __future__ import annotations

import re
import shlex
from dataclasses import replace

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
    XtbOptions,
    coordinates_from_molecule,
    sanitize_title,
    validate_calculation_input,
)
from molecule_editor.core.psi4_options import Psi4Options
from molecule_editor.core.lammps_options import LammpsOptions
from molecule_editor.core.gaussian_input_writer import gaussian_input_text
from molecule_editor.core.gaussian_keywords import route_section
from molecule_editor.core.xtb_input_writer import xtb_preview_text
from molecule_editor.core.psi4_input_writer import psi4_input_text
from molecule_editor.core.lammps_input_writer import lammps_input_text
from molecule_editor.core.grrm17_input_writer import grrm17_input_text
from molecule_editor.core.gaussian_link1 import build_link1_calculation
from molecule_editor.gui.calculation_setup.basic_tab import job_type_from_label


class CalculationSetupInputModelMixin:
    def _current_calculation_input(self) -> CalculationInput:
        program_text = self.program_combo.currentText()
        if program_text == "GRRM17":
            program = Program.GRRM17
        elif program_text == "xTB":
            program = Program.XTB
        elif program_text == "PSI4":
            program = Program.PSI4
        elif program_text == "LAMMPS":
            program = Program.LAMMPS
        else:
            program = Program.GAUSSIAN
        title = self._safe_title()
        job_type = job_type_from_label(self.job_combo.currentText())
        gaussian_options = GaussianOptions(
            method=self.gaussian_method_combo.currentText().strip(),
            basis=self.basis_combo.currentText().strip(),
            spin_restriction=self.restriction_combo.currentText().strip(),
            dispersion=self.dispersion_combo.currentText().strip(),
            solvent_method=self.gaussian_solvent_method_combo.currentText().strip(),
            solvent=self.gaussian_solvent_combo.currentText().strip(),
            opt_option=self.opt_convergence_combo.currentText().strip(),
            freq_option=self.freq_option_combo.currentText().strip(),
            integral_grid=self.integral_grid_combo.currentText().strip(),
            population=self.pop_analysis_combo.currentText().strip(),
            guess=self.guess_combo.currentText().strip(),
            td=TDOptions(
                enabled=self.excited_state_check.isChecked() or job_type == JobType.TD,
                nstates=self.td_nstates_spin.value(),
                root=self.td_root_spin.value(),
                spin=self.td_spin_combo.currentText().strip(),
            ),
            scf=SCFOptions(
                convergence=self.scf_combo.currentText().strip(),
                max_cycles=self.scf_max_cycles_spin.value(),
            ),
            link0=Link0Options(
                chk=self.chk_name_edit.text().strip() or f"{title}.chk",
                oldchk=self.oldchk_name_edit.text().strip(),
                rwf=self.rwf_name_edit.text().strip(),
                nprocshared=self.nproc_spin.value(),
                memory_gb=self.memory_spin.value(),
            ),
            modredundant=ModRedundantBlock.from_text(self.scan_modredundant_edit.toPlainText()),
            additional_input=tuple(
                line.rstrip()
                for line in self.additional_input_edit.toPlainText().splitlines()
                if line.strip()
            ),
            extra_keywords=tuple(
                part.strip()
                for part in shlex.split(self.extra_keywords_edit.text().strip())
            ) if self.extra_keywords_edit.text().strip() else (),
            irc_direction="Forward" if self.irc_direction_combo.currentText() == "順方向" else "Reverse",
            irc_maxpoints=self.irc_maxpoints_spin.value(),
        )
        xtb_options = XtbOptions(
            method=self.xtb_method_combo.currentText().strip(),
            solvent_method=self.xtb_solvent_method_combo.currentText().strip(),
            solvent=self.xtb_solvent_combo.currentText().strip(),
            opt_level=self.xtb_opt_level_combo.currentText().strip() or "normal",
            hessian_after_opt=self.xtb_hessian_after_opt_check.isChecked(),
            parallel=self.xtb_parallel_spin.value(),
            accuracy=float(self.xtb_accuracy_spin.value()),
            electronic_temperature=self.xtb_etemp_spin.value(),
            iterations=self.xtb_iterations_spin.value(),
            gradient=self.xtb_gradient_check.isChecked(),
            constraints=tuple(line.strip() for line in self.xtb_constraints_edit.toPlainText().splitlines() if line.strip()),
            md_enabled=self.xtb_md_enabled_check.isChecked(),
            md_temperature=float(self.xtb_md_temperature_spin.value()),
            md_time_ps=float(self.xtb_md_time_spin.value()),
            md_timestep_fs=float(self.xtb_md_timestep_spin.value()),
            md_dump_fs=float(self.xtb_md_dump_spin.value()),
            extra_flags=(self.xtb_extra_flags_edit.text().strip(),) if self.xtb_extra_flags_edit.text().strip() else (),
        )
        psi4_options = Psi4Options(
            method=self.gaussian_method_combo.currentText().strip().lower() or "b3lyp",
            basis=self.basis_combo.currentText().strip().lower() or "def2-svp",
            reference="uhf" if self.multiplicity_spin.value() > 1 else "rhf",
            memory_gb=self.memory_spin.value(),
            threads=self.nproc_spin.value(),
            solvent_method=self.gaussian_solvent_method_combo.currentText().strip(),
            solvent=self.gaussian_solvent_combo.currentText().strip(),
            properties=("dipole",),
        )
        lammps_options = LammpsOptions(
            minimize=job_type == JobType.OPTIMIZATION,
            run_steps=0 if job_type == JobType.OPTIMIZATION else 1000,
        )
        grrm_job = self.job_combo.currentText().strip().upper()
        is_sc_afir = grrm_job == "SC-AFIR"
        grrm_options = GrrmOptions(
            job_type=self.job_combo.currentText().strip() or "SC-AFIR",
            method=self.grrm_method_combo.currentText().strip(),
            basis=self.grrm_basis_combo.currentText().strip(),
            route_text=str(getattr(self, "_grrm_route_text", "")),
            gamma=float(self.grrm_gamma_spin.value()),
            gamma_set=float(self.grrm_gamma_set_spin.value()) if self.grrm_gamma_set_check.isChecked() else None,
            add_interaction_enabled=self.grrm_add_interaction_check.isChecked(),
            target_atoms=self._parse_grrm_indices(self.grrm_target_edit.text()) if is_sc_afir else (),
            mc_part_numbers=self._grrm_part_numbers(),
            mc_fragment_1=self._parse_grrm_indices(self.grrm_fragment_1_edit.text()),
            mc_fragment_2=self._parse_grrm_indices(self.grrm_fragment_2_edit.text()),
            interaction_fragments=() if is_sc_afir else self._grrm_fragments(),
            interaction_pairs=() if is_sc_afir else tuple(line.strip() for line in self.grrm_interaction_pairs_edit.toPlainText().splitlines() if line.strip()),
            n_fault=int(self.grrm_nfault_spin.value()) if self.grrm_nfault_check.isChecked() else None,
            n_sample=int(self.grrm_nsample_spin.value()) if self.grrm_nsample_check.isChecked() else None,
            sc_find_udc=self.grrm_find_udc_check.isChecked(),
            no_bond_rearrange=self.grrm_no_bond_rearrange_check.isChecked(),
            max_path=int(self.grrm_max_path_spin.value()) if self.grrm_max_path_check.isChecked() else None,
            infile=self.grrm_infile_edit.text().strip(),
            external_link=self.grrm_link_edit.text().strip(),
            gau_memory_mw=int(self.grrm_gaumem_spin.value()) if self.grrm_gaumem_check.isChecked() else None,
            gau_processors=int(self.grrm_gauproc_spin.value()) if self.grrm_gauproc_check.isChecked() else None,
            gaussian_input_bottom=tuple(line.rstrip() for line in self.grrm_gauinpb_edit.toPlainText().splitlines() if line.strip()),
            guided_options=self._grrm_guided_options(),
            verbatim_options=tuple(getattr(self, "_grrm_verbatim_options", ()) or ()),
            extra_options=tuple(line.rstrip() for line in self.grrm_extra_options_edit.toPlainText().splitlines() if line.strip()),
            external_atoms=self._parse_grrm_indices(self.grrm_external_atoms_edit.text()),
            frozen_atoms=self._parse_grrm_indices(self.grrm_frozen_atoms_edit.text()),
            product_coordinates=self._parse_grrm_coordinates(self.grrm_product_edit.toPlainText()),
            reactant_coordinates=self._parse_grrm_coordinates(self.grrm_reactant_edit.toPlainText()),
        )
        step = JobStep(job_type=job_type, gaussian_options=gaussian_options, xtb_options=xtb_options, psi4_options=psi4_options, lammps_options=lammps_options, grrm_options=grrm_options)
        calc = CalculationInput(
            program=program,
            title=title,
            charge=self.charge_spin.value(),
            multiplicity=self.multiplicity_spin.value(),
            coordinates=coordinates_from_molecule(self.molecule),
            steps=(step,),
            note=self.job_note_edit.toPlainText().strip() if hasattr(self, "job_note_edit") else "",
        )
        if program == Program.GAUSSIAN and getattr(self, "_gaussian_link1_plan", None) is not None:
            calc = build_link1_calculation(calc, self._gaussian_link1_plan)
        if program == Program.GAUSSIAN:
            postprocess_formchk = bool(getattr(self, "_gaussian_postprocess_formchk", False))
            postprocess_cube_requests = tuple(getattr(self, "_gaussian_postprocess_cube_requests", ()))
            postprocess_mo_indices = tuple(getattr(self, "_gaussian_postprocess_mo_indices", ()))
            if postprocess_formchk or postprocess_cube_requests or postprocess_mo_indices:
                steps = tuple(
                    replace(
                        existing_step,
                        gaussian_options=replace(
                            existing_step.gaussian_options,
                            postprocess_formchk=postprocess_formchk,
                            postprocess_cube_requests=postprocess_cube_requests,
                            postprocess_mo_indices=postprocess_mo_indices,
                        ),
                    )
                    for existing_step in calc.steps
                )
                calc = replace(calc, steps=steps)
        return calc

    def _build_gaussian_route_preview_text(self) -> str:
        calc = self._current_calculation_input()
        if calc.program != Program.GAUSSIAN:
            return "RouteプレビューはGaussian入力で利用できます。"
        step = calc.first_step
        return route_section(step.job_type, step.gaussian_options)

    def _build_validation_summary_text(self) -> str:
        calc = self._current_calculation_input()
        result = validate_calculation_input(calc)
        if not result.issues:
            return "検証上の問題はありません。"
        return "\n".join(f"{issue.severity.value.upper()} [{issue.code}]: {issue.message}" for issue in result.issues)

    def _build_gaussian_input_text(self) -> str:
        return gaussian_input_text(self._current_calculation_input())

    def _build_xtb_input_text(self) -> str:
        title = self._safe_title()
        return xtb_preview_text(self._current_calculation_input(), xyz_name=f"{title}.xyz")

    def _build_psi4_input_text(self) -> str:
        return psi4_input_text(self._current_calculation_input())

    def _build_lammps_input_text(self) -> str:
        return lammps_input_text(self._current_calculation_input())

    def _build_grrm17_input_text(self) -> str:
        calc = self._current_calculation_input()
        return grrm17_input_text(calc, validate=False)

    @staticmethod
    def _parse_grrm_indices(text: str) -> tuple[int, ...]:
        values: list[int] = []
        for token in re.split(r"[\s,]+", text.strip()):
            if not token:
                continue
            if "-" in token:
                first, last = token.split("-", 1)
                try:
                    start, stop = int(first), int(last)
                except ValueError:
                    continue
                values.extend(range(start, stop + 1))
            else:
                try:
                    values.append(int(token))
                except ValueError:
                    continue
        return tuple(values)

    @staticmethod
    def _parse_grrm_coordinates(text: str) -> tuple[Coordinate, ...]:
        values: list[Coordinate] = []
        for line in text.splitlines():
            fields = line.split()
            if len(fields) < 4:
                continue
            try:
                values.append(Coordinate(fields[0], float(fields[1]), float(fields[2]), float(fields[3])))
            except ValueError:
                continue
        return tuple(values)

    def _atoms(self):
        mol = self.molecule
        return list(getattr(mol, "atoms", []) or []) if mol is not None else []

    def _coordinate_lines(self) -> list[str]:
        atoms = self._atoms()
        if not atoms:
            return ["C     0.000000    0.000000    0.000000"]
        return [f"{atom.symbol:<2s} {float(atom.x):>12.6f} {float(atom.y):>12.6f} {float(atom.z):>12.6f}" for atom in atoms]

    def _safe_title(self) -> str:
        mol = self.molecule
        raw = ""
        if mol is not None:
            raw = getattr(mol, "name", "") or getattr(mol, "path", "") or "molecule"
        raw = raw or "molecule"
        raw = re.sub(r"\.[A-Za-z0-9]+$", "", raw)
        safe = re.sub(r"[^0-9A-Za-z_\-]+", "_", raw).strip("_")
        return safe or "molecule"
