from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys


def _run_trace_script(tmp_path: Path, script: str) -> dict:
    env = dict(os.environ)
    env["MOLEVIA_STARTUP_TRACE"] = "1"
    env["PYTHONPATH"] = str(Path.cwd())
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_gaussian_reader_emits_format_specific_spans(tmp_path: Path) -> None:
    path = tmp_path / "sample.log"
    path.write_text(
        """
 Entering Gaussian System
 ----------------------------------------------------------------------
 #p hf/sto-3g opt
 ----------------------------------------------------------------------
 Trace test
 ----------------------------------------------------------------------
 Charge = 0 Multiplicity = 1
 Standard orientation:
 ---------------------------------------------------------------------
 Center     Atomic      Atomic             Coordinates (Angstroms)
 Number     Number       Type             X           Y           Z
 ---------------------------------------------------------------------
      1          6           0        0.000000    0.000000    0.000000
 ---------------------------------------------------------------------
 SCF Done:  E(RHF) =  -37.0000000000     A.U. after   8 cycles
 Normal termination of Gaussian
""".lstrip(),
        encoding="utf-8",
    )
    payload = _run_trace_script(
        tmp_path,
        f"""
import json
from molecule_editor.core.gaussian_log import read_gaussian_log_all
from molecule_editor.core.startup_trace import startup_trace_snapshot
read_gaussian_log_all({str(path)!r})
print(json.dumps(startup_trace_snapshot()))
""",
    )
    names = set(payload["span_summary"])
    assert {
        "gaussian.read_text",
        "gaussian.index_jobs",
        "gaussian.parse_jobs",
        "gaussian.job_index",
        "gaussian.single_pass_index",
        "gaussian.index_orientations",
        "gaussian.index_scf",
        "gaussian.index_forces",
        "gaussian.index_mulliken",
        "gaussian.build_frame",
        "gaussian.finalize_frame",
        "gaussian.shared_metadata",
    } <= names


def test_cif_reader_emits_parse_crystal_and_initial_display_spans(tmp_path: Path) -> None:
    path = tmp_path / "sample.cif"
    path.write_text(
        """data_trace
_cell_length_a 10
_cell_length_b 10
_cell_length_c 10
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_space_group_name_H-M_alt 'P 1'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
C1 C 0.1 0.2 0.3
O1 O 0.2 0.2 0.3
""",
        encoding="utf-8",
    )
    payload = _run_trace_script(
        tmp_path,
        f"""
import json
from molecule_editor.core.molecule_io import read_cif_all
from molecule_editor.core.startup_trace import startup_trace_snapshot
read_cif_all({str(path)!r})
print(json.dumps(startup_trace_snapshot()))
""",
    )
    names = set(payload["span_summary"])
    assert "cif.detect_loader" in names
    assert "cif.parse_blocks" in names
    assert "cif.build_crystal" in names
    assert "cif.standardization" not in names
    assert "cif.diagnostics" not in names
    assert "cif.initial_display" in names


def test_fchk_reader_emits_field_materialization_and_metadata_spans(tmp_path: Path) -> None:
    path = tmp_path / "sample.fchk"
    path.write_text(
        """Trace fchk
# HF/STO-3G
Number of atoms                            I                1
Charge                                     I                0
Multiplicity                               I                1
Number of alpha electrons                  I                1
Number of beta electrons                   I                1
Number of basis functions                  I                1
Number of independent functions            I                1
Total Energy                               R       -3.700000000000E+01
Atomic numbers                             I   N=           1
 6
Current cartesian coordinates              R   N=           3
 0.0 0.0 0.0
Shell types                                I   N=           1
 0
Alpha Orbital Energies                     R   N=           1
 -1.0
Alpha MO coefficients                      R   N=           1
 1.0
""",
        encoding="utf-8",
    )
    payload = _run_trace_script(
        tmp_path,
        f"""
import json
from molecule_editor.core.fchk import read_fchk
from molecule_editor.core.startup_trace import startup_trace_snapshot
read_fchk({str(path)!r})
print(json.dumps(startup_trace_snapshot()))
""",
    )
    names = set(payload["span_summary"])
    assert {
        "fchk.import_reader_core",
        "fchk.import_rendering_helpers",
        "fchk.read_text",
        "fchk.scan_fields",
        "fchk.parse_fields",
        "fchk.materialize_geometry",
        "fchk.materialize_charges",
        "fchk.build_atoms_and_bonds",
        "fchk.build_orbital_records",
        "fchk.metadata",
    } <= names


def test_format_specific_trace_points_are_present_in_fchk_and_tree_sources() -> None:
    fchk = Path("molecule_editor/core/fchk.py").read_text(encoding="utf-8")
    tree = Path("molecule_editor/gui/main_window_file_tree.py").read_text(encoding="utf-8")
    tool_area = Path("molecule_editor/gui/calculation_browser/tool_area.py").read_text(encoding="utf-8")
    for name in (
        "fchk.import_reader_core",
        "fchk.import_rendering_helpers",
        "fchk.scan_fields",
        "fchk.materialize_geometry",
        "fchk.materialize_charges",
        "fchk.build_atoms_and_bonds",
        "fchk.build_orbital_records",
        "fchk.metadata",
    ):
        assert name in fchk
    for name in (
        "file_tree.create_nodes",
        "file_tree.initial_selection",
        "file_tree.selection_callbacks",
    ):
        assert name in tree
    assert "tool_area.update_after_open" in tool_area
