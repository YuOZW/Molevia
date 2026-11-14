from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]

# This audit is deliberately whitelist/contract based. Molevia legitimately uses
# English technical identifiers (Gaussian route keywords, file extensions,
# scheduler names, internal enum values, etc.), so a blanket ASCII detector would
# report large numbers of false positives and could tempt functional strings to be
# translated.
FORBIDDEN_GUI_LITERALS = {
    "Volume/Grid Manager",
    "Volume/Grid Manager...",
    "Remote Profile Manager",
    "Remote submit preview",
    "Environment setup lines",
    "Program commands (program=template)",
    "Validation",
    "Validation summary",
    "Validation messages",
    "View along",
    "Unit cell",
    "Packing preset",
    "Thin black",
    "Publication box",
    "Cell frame",
    "Atom labels",
    "Contact labels",
    "Translucent",
    "Wireframe",
    "Solid",
    "Major component",
    "PDB residue情報を保持する",
    "SDF property fieldsを保持する",
    "Calculation timeline",
    "Calculation result tables",
    "No tabular calculation results are available.",
    "No data",
    "Copy current table as CSV",
    "Start animation",
    "Stop animation",
    "Reverse",
    "Once",
    "Loop",
    "Ping-pong",
    "Trajectory Viewer",
    "Trajectory Viewer...",
    "Interaction Explorer",
    "Interaction Explorer...",
    "Remote Job Dashboard",
    "Remote Job Dashboard...",
    "Gaussian keyword dictionary",
    "Gaussian Route Builder",
    "Gaussian Link1 / multi-step editor",
    "Gaussian FCHK/Cube post-processing",
    "Route preview",
    "Input preview",
    "Calculation result tables",
    "Calculation timeline",
    "MO / charge / NMR tables",
    "No MO / charge / NMR property tables are available.",
    "Close",
    "Export PNG...",
    "Copy sticks CSV",
    "Copy broadened CSV",
    "Copy energy CSV",
    "Copy convergence CSV",
    "Apply settings",
    "Vibration animation settings",
    "Show vibration direction arrows",
    "Show force arrows",
    "Dipole arrow",
    "Calculation result tables",
    "統合Result Dashboard",
    "統合Result Dashboard...",
    "Result Dashboardを読み込み中...",
    "Job Dashboardを読み込み中...",
    "Trajectory frame",
    "結果をVolume Managerへ追加",
    "Volume Managerに利用可能なグリッドがありません。",
    "投入Preview...",
    "Remote profile読込...",
    "Gaussian tools",
    "Template適用",
}

FORBIDDEN_MODEL_PHRASES = {
    "Profile name is empty.",
    "Example placeholder host cannot be used for submission.",
    "Environment lines contain the word 'password'. Secrets should not be stored in profiles.",
    "Geometry optimization.",
    "Examples: ",
    "Validation:",
    "TDDFT excited-state calculation template.",
    "Gaussian NMR/GIAO template.",
    "Gaussian IRC template.",
    "Gaussian relaxed scan template with a placeholder bond scan.",
}

_MODEL_TEXT_FILES = (
    "molecule_editor/gui/remote_profile_dialog_model.py",
    "molecule_editor/core/gaussian_keyword_dictionary.py",
    "molecule_editor/core/gaussian_route_builder.py",
    "molecule_editor/core/calculation_templates.py",
)


FORBIDDEN_DOC_PHRASES = {
    "# Molevia keyboard shortcuts",
    "# Molevia beta known limitations",
    "# License and third-party information",
    "# Molevia Quick Start Tutorial",
    "# Molevia troubleshooting",
    "# Molevia user manual",
    "# Molevia workflow guide",
    "# Calculation input setup",
    "# Crystal contacts and packing exploration",
    "# Cube / ESP / surface workflow",
    "# Gaussian calculation results",
    "# LAMMPS workflow",
    "# Molecule editing",
    "# PSI4 workflow",
    "# Remote Gaussian workflow",
    "# xTB workflow",
    "Typical workflow",
    "Related Help",
    "Recommended first use",
}

_VISIBLE_METHODS = {
    "setWindowTitle",
    "setToolTip",
    "setPlaceholderText",
    "showMessage",
    "addItem",
    "setText",
    "setHeaderLabels",
    "setHorizontalHeaderLabels",
    "addRow",
}
_VISIBLE_CONSTRUCTORS = {
    "QLabel",
    "QPushButton",
    "QCheckBox",
    "QGroupBox",
    "QRadioButton",
    "QAction",
}


@dataclass(frozen=True)
class Finding:
    path: Path
    line: int
    text: str

    def display(self) -> str:
        return f"{self.path.relative_to(ROOT)}:{self.line}: {self.text!r}"


def _literal_strings(node: ast.AST) -> Iterable[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        for item in node.elts:
            yield from _literal_strings(item)


def _call_name(call: ast.Call) -> str:
    func = call.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def audit_gui_literals(root: Path = ROOT) -> list[Finding]:
    findings: list[Finding] = []
    paths = list((root / "molecule_editor" / "gui").rglob("*.py"))
    paths += [
        root / "molecule_editor" / "config" / "constants.py",
        root / "molecule_editor" / "crystal" / "packing_workflow.py",
    ]
    for path in paths:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = _call_name(node)
            candidates: list[str] = []
            if name in _VISIBLE_METHODS | _VISIBLE_CONSTRUCTORS:
                for arg in node.args:
                    candidates.extend(_literal_strings(arg))
            elif name == "addTab" and len(node.args) >= 2:
                candidates.extend(_literal_strings(node.args[1]))
            elif name in {"information", "warning", "critical", "question"}:
                # QMessageBox title/body are positional arguments 1 and 2.
                for arg in node.args[1:3]:
                    candidates.extend(_literal_strings(arg))
            for text in candidates:
                if text in FORBIDDEN_GUI_LITERALS:
                    findings.append(Finding(path, getattr(node, "lineno", 0), text))
    return findings


def audit_model_generated_text(root: Path = ROOT) -> list[Finding]:
    findings: list[Finding] = []
    for relative in _MODEL_TEXT_FILES:
        path = root / relative
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                continue
            for phrase in FORBIDDEN_MODEL_PHRASES:
                if phrase in node.value:
                    findings.append(Finding(path, getattr(node, "lineno", 0), phrase))
    return findings


def audit_help_documents(root: Path = ROOT) -> list[Finding]:
    findings: list[Finding] = []
    docs = root / "docs" / "user"
    for path in docs.rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        for phrase in FORBIDDEN_DOC_PHRASES:
            if phrase not in text:
                continue
            for number, line in enumerate(lines, start=1):
                if phrase in line:
                    findings.append(Finding(path, number, phrase))
                    break
    return findings


def audit_user_visible_strings(root: Path = ROOT) -> list[Finding]:
    return [*audit_gui_literals(root), *audit_model_generated_text(root), *audit_help_documents(root)]


def main() -> int:
    findings = audit_user_visible_strings()
    if findings:
        print("User-visible English/mixed-English audit failed:")
        for finding in findings:
            print(" -", finding.display())
        return 1
    print("user-visible Japanese string audit OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
