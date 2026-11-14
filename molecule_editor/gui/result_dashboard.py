from __future__ import annotations

"""Program-neutral result dashboard model and optional Qt dialog.

The non-GUI model is intentionally usable without PySide6/VTK so it can be
covered in lightweight CI.  When PySide6 is available, ``ResultDashboardDialog``
provides a compact Chemcraft-style overview for Gaussian/xTB/PSI4/LAMMPS
calculation documents without replacing the existing Gaussian-specific browser.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from molecule_editor.core.models import Molecule
from molecule_editor.core.program_registry import get_program, normalize_program_id

try:  # Keep the model importable in non-GUI test environments.
    from PySide6 import QtCore, QtGui, QtWidgets
except Exception:  # pragma: no cover - exercised in environments without PySide6
    QtCore = None  # type: ignore[assignment]
    QtGui = None  # type: ignore[assignment]
    QtWidgets = None  # type: ignore[assignment]


# Section titles are user-visible and Japanese. English aliases remain accepted
# by the model API so plugins/tests written against earlier beta releases do not
# break solely because the presentation language changed in beta 1.3.21.
SECTION_TITLE_ALIASES = {
    "Summary": "概要",
    "Result tree": "結果ツリー",
    "Optimization steps": "最適化ステップ",
    "Energy timeline": "エネルギー推移",
    "Energy table": "エネルギーテーブル",
    "Convergence table": "収束テーブル",
    "Final structure": "最終構造",
    "Route / input": "Route／入力",
    "Frequencies": "振動数",
    "Atomic charges": "原子電荷",
    "Dipole": "双極子",
    "Warnings / errors": "警告／エラー",
    "Thermo timeline": "Thermo推移",
    "Trajectory": "トラジェクトリ",
    "Messages": "メッセージ",
    "Raw log jumps": "生ログ参照位置",
}
SECTION_EXPORT_SLUGS = {
    "結果ツリー": "result_tree",
    "概要": "summary",
    "最適化ステップ": "optimization_steps",
    "エネルギー推移": "energy_timeline",
    "エネルギーテーブル": "energy_table",
    "収束テーブル": "convergence_table",
    "最終構造": "final_structure",
    "Route／入力": "route_input",
    "振動数": "frequencies",
    "原子電荷": "atomic_charges",
    "双極子": "dipole",
    "警告／エラー": "warnings_errors",
    "Thermo推移": "thermo_timeline",
    "トラジェクトリ": "trajectory",
    "メッセージ": "messages",
    "生ログ参照位置": "raw_log_jumps",
}
COLUMN_LABELS = {
    "property": "プロパティ",
    "value": "値",
    "level": "階層",
    "item": "項目",
    "count": "件数",
    "section": "セクション",
    "label": "ラベル",
    "line_number": "行番号",
    "step": "ステップ",
    "energy": "エネルギー",
    "energy_hartree": "エネルギー / Hartree",
    "predicted_change": "予測変化量",
    "method": "計算手法",
    "cycles": "サイクル数",
    "threshold": "しきい値",
    "converged": "収束",
    "severity": "重要度",
    "text": "メッセージ",
    "index": "番号",
    "frequency": "振動数",
    "frequency_cm1": "振動数 / cm⁻¹",
    "ir_intensity": "IR強度",
    "raman_activity": "Raman活性",
    "atom_index": "原子番号",
    "symbol": "元素",
    "charge": "電荷",
    "kind": "種類",
}


@dataclass(frozen=True)
class ResultDashboardSection:
    title: str
    rows: tuple[dict[str, Any], ...] = ()
    text: str = ""

    @property
    def is_empty(self) -> bool:
        return not self.rows and not self.text.strip()

    @property
    def columns(self) -> tuple[str, ...]:
        ordered: list[str] = []
        for row in self.rows:
            for key in row.keys():
                if str(key) not in ordered:
                    ordered.append(str(key))
        return tuple(ordered)

    def to_tsv(self) -> str:
        if self.rows:
            columns = self.columns
            lines = ["\t".join(columns)]
            for row in self.rows:
                lines.append("\t".join(_format_cell(row.get(col, "")) for col in columns))
            return "\n".join(lines).rstrip() + "\n"
        return self.text.rstrip() + ("\n" if self.text.strip() else "")


@dataclass(frozen=True)
class RawLogJumpTarget:
    label: str
    line_index: int
    section: str = ""

    @property
    def line_number(self) -> int:
        return int(self.line_index) + 1

    def as_row(self) -> dict[str, Any]:
        return {"section": self.section, "label": self.label, "line_number": self.line_number}


@dataclass(frozen=True)
class ResultDashboardModel:
    program_id: str
    program_name: str
    source_path: str = ""
    title: str = ""
    sections: tuple[ResultDashboardSection, ...] = field(default_factory=tuple)

    def section(self, title: str) -> ResultDashboardSection | None:
        requested = SECTION_TITLE_ALIASES.get(str(title), str(title))
        for sec in self.sections:
            if sec.title == requested:
                return sec
        return None

    def non_empty_sections(self) -> tuple[ResultDashboardSection, ...]:
        return tuple(sec for sec in self.sections if not sec.is_empty)

    def summary_text(self) -> str:
        lines = [self.title or self.program_name, f"プログラム: {self.program_name}"]
        if self.source_path:
            lines.append(f"参照元: {self.source_path}")
        for sec in self.sections:
            if sec.is_empty:
                continue
            lines.extend(["", sec.title])
            if sec.text.strip():
                lines.append(sec.text.strip())
            elif sec.rows:
                lines.append(f"{len(sec.rows)} 行")
        return "\n".join(lines).rstrip() + "\n"

    def to_markdown(self) -> str:
        lines = [f"# {self.title or self.program_name}", "", f"プログラム: {self.program_name}"]
        if self.source_path:
            lines.append(f"参照元: {self.source_path}")
        for sec in self.non_empty_sections():
            lines.extend(["", f"## {sec.title}", ""])
            if sec.rows:
                columns = sec.columns
                lines.append("| " + " | ".join(columns) + " |")
                lines.append("|" + "|".join("---" for _ in columns) + "|")
                for row in sec.rows:
                    lines.append("| " + " | ".join(_format_cell(row.get(col, "")) for col in columns) + " |")
            else:
                lines.append(sec.text.strip())
        return "\n".join(lines).rstrip() + "\n"

    def export_bundle(self) -> dict[str, str]:
        bundle = {"summary.md": self.to_markdown()}
        for sec in self.non_empty_sections():
            safe = SECTION_EXPORT_SLUGS.get(sec.title) or _safe_filename(sec.title.lower().replace(" ", "_"))
            bundle[f"{safe}.tsv"] = sec.to_tsv()
        return bundle


def _format_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.10g}"
    if isinstance(value, (list, tuple)):
        return ", ".join(_format_cell(v) for v in value)
    return str(value).replace("\n", " ").replace("\r", " ")


def _safe_filename(name: str) -> str:
    keep = []
    for ch in name:
        if ch.isalnum() or ch in {"_", "-", "."}:
            keep.append(ch)
        else:
            keep.append("_")
    out = "".join(keep).strip("._")
    return out or "section"


def _program_name(pid: str, fallback: str = "") -> str:
    cap = get_program(pid)
    return cap.display_name if cap is not None else (fallback or pid or "計算")


def _as_rows(values: Any) -> tuple[dict[str, Any], ...]:
    if isinstance(values, list):
        return tuple(dict(v) for v in values if isinstance(v, Mapping))
    if isinstance(values, tuple):
        return tuple(dict(v) for v in values if isinstance(v, Mapping))
    return ()


def _rows_from_sequence(values: Any, key: str = "value") -> tuple[dict[str, Any], ...]:
    if isinstance(values, Sequence) and not isinstance(values, (str, bytes, bytearray)):
        rows: list[dict[str, Any]] = []
        for i, value in enumerate(values, start=1):
            if isinstance(value, Mapping):
                row = dict(value)
                row.setdefault("index", i)
                rows.append(row)
            else:
                rows.append({"index": i, key: value})
        return tuple(rows)
    return ()


def _trajectory_metadata(md: Mapping[str, Any]) -> Mapping[str, Any]:
    traj = md.get("trajectory_result")
    if isinstance(traj, Mapping):
        return traj
    return {}


def _calculation_result_metadata(md: Mapping[str, Any]) -> Mapping[str, Any]:
    result = md.get("calculation_result")
    if isinstance(result, Mapping):
        return result
    return {}


def _calculation_overview_metadata(md: Mapping[str, Any]) -> Mapping[str, Any]:
    overview = md.get("calculation_overview")
    if isinstance(overview, Mapping):
        return overview
    return {}



def _first_present(mapping: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in mapping and mapping.get(key) not in (None, ""):
            return mapping.get(key)
    return None


def _line_number(value: Any) -> int | None:
    try:
        return int(value) + 1
    except Exception:
        return None


def _atoms_formula(atoms: Sequence[Any]) -> str:
    counts: dict[str, int] = {}
    for atom in atoms:
        symbol = str(getattr(atom, "symbol", "") or "?")
        counts[symbol] = counts.get(symbol, 0) + 1
    if not counts:
        return ""
    ordered = []
    for symbol in ("C", "H"):
        if symbol in counts:
            n = counts.pop(symbol)
            ordered.append(symbol if n == 1 else f"{symbol}{n}")
    for symbol in sorted(counts):
        n = counts[symbol]
        ordered.append(symbol if n == 1 else f"{symbol}{n}")
    return "".join(ordered)


def _energy_rows(result: Mapping[str, Any], md: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
    rows = [dict(row) for row in _as_rows(result.get("energies"))]
    if not rows:
        for rec in _as_rows(md.get("scf_history")):
            row = {
                "step": rec.get("step", len(rows) + 1),
                "energy_hartree": rec.get("energy"),
                "cycles": rec.get("cycles"),
                "method": rec.get("method"),
            }
            line_no = _line_number(rec.get("line_index"))
            if line_no is not None:
                row["line_number"] = line_no
            rows.append(row)
    if not rows and md.get("latest_energy_hartree") is not None:
        rows.append({"step": md.get("optimization_step") or md.get("frame_index") or 1, "energy_hartree": md.get("latest_energy_hartree"), "label": "最新"})
    for i, row in enumerate(rows, start=1):
        row.setdefault("step", i)
        if "energy" in row and "energy_hartree" not in row:
            row["energy_hartree"] = row.get("energy")
    return tuple(rows)


def _optimization_rows(md: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
    history = _as_rows(md.get("optimization_history"))
    rows: list[dict[str, Any]] = []
    for i, rec in enumerate(history, start=1):
        thresholds = rec.get("thresholds") if isinstance(rec.get("thresholds"), Sequence) else []
        ok_values = [bool(th.get("ok")) for th in thresholds if isinstance(th, Mapping) and "ok" in th]
        row = {
            "step": rec.get("step", i),
            "threshold_count": len(thresholds),
            "converged": all(ok_values) if ok_values else "",
            "predicted_change": rec.get("predicted_change"),
            "message": rec.get("message", ""),
        }
        line_no = _line_number(rec.get("line_index"))
        if line_no is not None:
            row["line_number"] = line_no
        rows.append(row)
    if not rows and md.get("optimization_step") is not None:
        rows.append({"step": md.get("optimization_step"), "message": md.get("step_summary", "")})
    return tuple(rows)


def _convergence_rows(md: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
    rows: list[dict[str, Any]] = []
    history = _as_rows(md.get("optimization_history"))
    for rec in history:
        step = rec.get("step", len(rows) + 1)
        line_no = _line_number(rec.get("line_index"))
        thresholds = rec.get("thresholds")
        if not isinstance(thresholds, Sequence) or isinstance(thresholds, (str, bytes, bytearray)):
            continue
        for th in thresholds:
            if not isinstance(th, Mapping):
                continue
            row = {
                "step": step,
                "item": th.get("name") or th.get("item") or th.get("raw", ""),
                "value": th.get("value"),
                "threshold": th.get("threshold"),
                "converged": th.get("ok"),
            }
            if line_no is not None:
                row["line_number"] = line_no
            rows.append(row)
    if not rows:
        for th in _as_rows(md.get("optimization_thresholds")):
            row = {
                "step": md.get("optimization_step") or 1,
                "item": th.get("name") or th.get("item") or th.get("raw", ""),
                "value": th.get("value"),
                "threshold": th.get("threshold"),
                "converged": th.get("ok"),
            }
            rows.append(row)
    return tuple(rows)


def _message_rows(result: Mapping[str, Any], md: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
    rows: list[dict[str, Any]] = []
    for msg in _as_rows(md.get("gaussian_messages")):
        row = {"severity": msg.get("severity", "info"), "text": msg.get("text", "")}
        line_no = _line_number(msg.get("line_index"))
        if line_no is not None:
            row["line_number"] = line_no
        rows.append(row)
    messages = result.get("messages") or md.get("calculation_messages")
    if isinstance(messages, str):
        messages = [messages]
    if isinstance(messages, Sequence) and not isinstance(messages, (str, bytes, bytearray)):
        for msg in messages:
            if isinstance(msg, Mapping):
                row = {"severity": msg.get("severity", "info"), "text": msg.get("text", msg)}
                line_no = _line_number(msg.get("line_index"))
                if line_no is not None:
                    row["line_number"] = line_no
                rows.append(row)
            elif str(msg).strip():
                rows.append({"severity": "info", "text": str(msg)})
    return tuple(rows)


def raw_log_jump_targets_for_molecule(mol: Molecule) -> tuple[RawLogJumpTarget, ...]:
    """Return known raw-log jump targets for result-dashboard rows.

    ``line_index`` values are kept zero-based internally by the parsers, while
    user-facing rows expose one-based ``line_number`` values.
    """

    md = mol.metadata or {}
    jumps: list[RawLogJumpTarget] = []
    for rec in _as_rows(md.get("scf_history")):
        if rec.get("line_index") is None:
            continue
        jumps.append(RawLogJumpTarget(f"SCFステップ {rec.get('step', len(jumps) + 1)}", int(rec["line_index"]), "エネルギーテーブル"))
    for rec in _as_rows(md.get("optimization_history")):
        if rec.get("line_index") is None:
            continue
        jumps.append(RawLogJumpTarget(f"最適化ステップ {rec.get('step', len(jumps) + 1)}", int(rec["line_index"]), "最適化ステップ"))
    for msg in _as_rows(md.get("gaussian_messages")):
        if msg.get("line_index") is None:
            continue
        label = str(msg.get("text") or msg.get("severity") or "メッセージ")
        jumps.append(RawLogJumpTarget(label[:80], int(msg["line_index"]), "警告／エラー"))
    return tuple(sorted(jumps, key=lambda j: j.line_index))


def _result_tree_rows(
    *,
    mol: Molecule,
    result: Mapping[str, Any],
    overview: Mapping[str, Any],
    energy_rows: Sequence[Mapping[str, Any]],
    optimization_rows: Sequence[Mapping[str, Any]],
    convergence_rows: Sequence[Mapping[str, Any]],
    message_rows: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, Any], ...]:
    md = mol.metadata or {}
    rows = [
        {"level": "ファイル", "item": Path(str(result.get("source_path") or overview.get("source_path") or mol.path or mol.name)).name, "count": overview.get("job_count", 1)},
        {"level": "ジョブ", "item": md.get("job_type") or result.get("title") or mol.name, "count": md.get("job_step_count") or md.get("frame_count") or 1},
    ]
    if optimization_rows:
        rows.append({"level": "解析", "item": "最適化ステップ", "count": len(optimization_rows)})
    if energy_rows:
        rows.append({"level": "解析", "item": "エネルギーテーブル", "count": len(energy_rows)})
    if convergence_rows:
        rows.append({"level": "解析", "item": "収束テーブル", "count": len(convergence_rows)})
    if result.get("frequencies") or md.get("frequencies"):
        rows.append({"level": "解析", "item": "振動数", "count": len(_as_rows(result.get("frequencies")) or _as_rows(md.get("frequencies")))})
    if result.get("charges") or md.get("mulliken_charges") or md.get("charge_populations"):
        populations = md.get("charge_populations") or {}
        population_values = next(iter(populations.values()), []) if isinstance(populations, dict) else []
        rows.append({"level": "解析", "item": "電荷", "count": len(_as_rows(result.get("charges"))) or len(md.get("mulliken_charges") or population_values)})
    if message_rows:
        rows.append({"level": "解析", "item": "警告／エラー", "count": len(message_rows)})
    return tuple(rows)


def _route_input_text(result: Mapping[str, Any], overview: Mapping[str, Any], md: Mapping[str, Any]) -> str:
    lines: list[str] = []
    route = str(md.get("route_text") or result.get("route_text") or "").strip()
    title = str(md.get("job_title") or result.get("title") or "").strip()
    charge_mult = md.get("charge_multiplicity")
    if route:
        lines.extend(["Route", route])
    if title:
        lines.extend(["", "タイトル", title])
    if charge_mult not in (None, ""):
        lines.extend(["", "電荷／多重度", _format_cell(charge_mult)])
    for key, label in (("method", "計算手法"), ("basis", "基底関数"), ("source_path", "参照元")):
        value = result.get(key) if key in result else overview.get(key)
        if value not in (None, ""):
            lines.extend(["", label, str(value)])
    return "\n".join(lines).strip()


def result_dashboard_model_from_molecule(mol: Molecule) -> ResultDashboardModel:
    md = mol.metadata or {}
    result = _calculation_result_metadata(md)
    overview = _calculation_overview_metadata(md)
    traj = _trajectory_metadata(md)
    pid = normalize_program_id(result.get("program_id") or overview.get("program_id") or traj.get("program") or md.get("program_id") or md.get("program"))
    pname = _program_name(pid, str(result.get("program") or overview.get("program") or traj.get("program") or "計算"))
    source = str(result.get("source_path") or overview.get("source_path") or traj.get("source_path") or md.get("file_path") or mol.path or "")
    title = str(result.get("title") or md.get("job_title") or traj.get("title") or mol.name)
    sections: list[ResultDashboardSection] = []

    energy_rows = _energy_rows(result, md)
    optimization_rows = _optimization_rows(md)
    convergence_rows = _convergence_rows(md)
    message_rows = _message_rows(result, md)
    raw_jumps = raw_log_jump_targets_for_molecule(mol)

    tree_rows = _result_tree_rows(
        mol=mol,
        result=result,
        overview=overview,
        energy_rows=energy_rows,
        optimization_rows=optimization_rows,
        convergence_rows=convergence_rows,
        message_rows=message_rows,
    )
    if tree_rows:
        sections.append(ResultDashboardSection("結果ツリー", rows=tree_rows))

    summary_rows = [
        {"property": "プログラム", "value": pname},
        {"property": "参照元", "value": source},
    ]
    for key, label in (("method", "計算手法"), ("basis", "基底関数"), ("charge", "電荷"), ("multiplicity", "多重度")):
        value = result.get(key) if key in result else overview.get(key)
        if value not in (None, ""):
            summary_rows.append({"property": label, "value": value})
    if md.get("frame_count") or md.get("trajectory_frame_count"):
        summary_rows.append({"property": "フレーム", "value": f"{md.get('frame_index') or md.get('trajectory_frame_index') or 1}/{md.get('frame_count') or md.get('trajectory_frame_count')}"})
    if md.get("job_index") is not None:
        summary_rows.append({"property": "ジョブ", "value": md.get("job_index")})
    if md.get("job_type"):
        summary_rows.append({"property": "ジョブ種類", "value": md.get("job_type")})
    if md.get("stability_mode"):
        summary_rows.append({
            "property": "安定性",
            "value": md.get("stability_mode_label") or md.get("stability_mode"),
        })
    if md.get("termination_status"):
        summary_rows.append({
            "property": "終了状態",
            "value": md.get("termination_status_label") or md.get("termination_status"),
        })
    sections.append(ResultDashboardSection("概要", rows=tuple(summary_rows)))

    if optimization_rows:
        sections.append(ResultDashboardSection("最適化ステップ", rows=optimization_rows))
    if energy_rows:
        # Keep the legacy section title for existing code and add an explicit v1 table.
        sections.append(ResultDashboardSection("エネルギー推移", rows=energy_rows))
        sections.append(ResultDashboardSection("エネルギーテーブル", rows=energy_rows))
    if convergence_rows:
        sections.append(ResultDashboardSection("収束テーブル", rows=convergence_rows))

    final_rows = [
        {"property": "名前", "value": mol.name},
        {"property": "原子数", "value": len(mol.atoms)},
    ]
    formula = _atoms_formula(mol.atoms)
    if formula:
        final_rows.append({"property": "分子式", "value": formula})
    if md.get("optimization_step") is not None:
        final_rows.append({"property": "最適化ステップ", "value": md.get("optimization_step")})
    if md.get("latest_energy_hartree") is not None:
        final_rows.append({"property": "最新エネルギー / Hartree", "value": md.get("latest_energy_hartree")})
    final_text = str(md.get("step_summary") or md.get("final_structure_summary") or "").strip()
    sections.append(ResultDashboardSection("最終構造", rows=tuple(final_rows), text=final_text))

    route_text = _route_input_text(result, overview, md)
    if route_text:
        sections.append(ResultDashboardSection("Route／入力", text=route_text))

    freqs = _as_rows(result.get("frequencies")) or _as_rows(md.get("frequencies"))
    if freqs:
        sections.append(ResultDashboardSection("振動数", rows=freqs))

    charges = _as_rows(result.get("charges"))
    if not charges:
        charge_values = md.get("mulliken_charges")
        populations = md.get("charge_populations") or {}
        if isinstance(populations, Mapping):
            selected_kind = str(md.get("charge_population_kind") or "")
            charge_values = populations.get(selected_kind) if selected_kind else None
            if not charge_values:
                charge_values = populations.get("Mulliken") or populations.get("NPA") or next(iter(populations.values()), [])
        charges = _rows_from_sequence(charge_values, key="charge")
    if charges:
        sections.append(ResultDashboardSection("原子電荷", rows=charges))

    dipole = result.get("dipole_debye") or md.get("dipole_moment_debye")
    if isinstance(dipole, Mapping):
        sections.append(ResultDashboardSection("双極子", rows=(dict(dipole),)))

    if message_rows:
        sections.append(ResultDashboardSection("警告／エラー", rows=message_rows))

    thermo = traj.get("thermo") if isinstance(traj, Mapping) else None
    if not isinstance(thermo, Mapping):
        thermo = md.get("thermo") if isinstance(md.get("thermo"), Mapping) else None
    if isinstance(thermo, Mapping):
        rows = _as_rows(thermo.get("rows"))
        sections.append(ResultDashboardSection("Thermo推移", rows=rows, text=f"{thermo.get('point_count', len(rows))} 点"))

    if traj or md.get("trajectory_frame_count") or md.get("frame_count"):
        trajectory_rows = [
            {"property": "フレーム数", "value": traj.get("frame_count", md.get("trajectory_frame_count", md.get("frame_count", 0)))},
            {"property": "現在のフレーム", "value": md.get("trajectory_frame_index", md.get("frame_index", 1))},
        ]
        if md.get("trajectory_timestep") is not None:
            trajectory_rows.append({"property": "タイムステップ", "value": md.get("trajectory_timestep")})
        if md.get("trajectory_time_ps") is not None:
            trajectory_rows.append({"property": "時間 / ps", "value": md.get("trajectory_time_ps")})
        sections.append(ResultDashboardSection("トラジェクトリ", rows=tuple(trajectory_rows)))

    # Preserve the older free-text Messages section for non-Gaussian readers that
    # report informational messages rather than warning/error records.
    messages_obj = result.get("messages") or (traj.get("messages") if isinstance(traj, Mapping) else None) or md.get("calculation_messages")
    if isinstance(messages_obj, Sequence) and not isinstance(messages_obj, (str, bytes, bytearray)):
        text = "\n".join(str(m) for m in messages_obj if not isinstance(m, Mapping) and str(m).strip())
        if text:
            sections.append(ResultDashboardSection("メッセージ", text=text))
    elif isinstance(messages_obj, str) and messages_obj.strip():
        sections.append(ResultDashboardSection("メッセージ", text=messages_obj))

    if raw_jumps:
        sections.append(ResultDashboardSection("生ログ参照位置", rows=tuple(j.as_row() for j in raw_jumps)))

    return ResultDashboardModel(pid, pname, source_path=source, title=title, sections=tuple(sections))


if QtWidgets is not None:

    class ResultDashboardDialog(QtWidgets.QDialog):  # type: ignore[misc]
        """Small Qt dashboard for program-neutral calculation results."""

        frameRequested = QtCore.Signal(object)  # type: ignore[union-attr]

        def __init__(self, model: ResultDashboardModel, parent: QtWidgets.QWidget | None = None) -> None:
            super().__init__(parent)
            self.model = model
            self.setWindowTitle("統合結果ダッシュボード")
            self.resize(860, 640)
            layout = QtWidgets.QVBoxLayout(self)
            header = QtWidgets.QLabel(f"<b>{model.title or model.program_name}</b><br>プログラム: {model.program_name}")
            header.setTextFormat(QtCore.Qt.TextFormat.RichText)
            header.setWordWrap(True)
            layout.addWidget(header)
            self.tabs = QtWidgets.QTabWidget()
            layout.addWidget(self.tabs, 1)
            self._populate_tabs()
            buttons = QtWidgets.QHBoxLayout()
            export_button = QtWidgets.QPushButton("一式を書き出し...")
            export_button.clicked.connect(self._export_bundle)
            copy_button = QtWidgets.QPushButton("概要をコピー")
            copy_button.clicked.connect(self._copy_summary)
            close_button = QtWidgets.QPushButton("閉じる")
            close_button.clicked.connect(self.accept)
            buttons.addWidget(export_button)
            buttons.addWidget(copy_button)
            buttons.addStretch(1)
            buttons.addWidget(close_button)
            layout.addLayout(buttons)

        def _populate_tabs(self) -> None:
            summary = QtWidgets.QPlainTextEdit(self.model.summary_text())
            summary.setReadOnly(True)
            self.tabs.addTab(summary, "概要")
            for section in self.model.sections:
                if section.title == "概要" or section.is_empty:
                    continue
                if section.rows:
                    self.tabs.addTab(self._table_for_section(section), section.title)
                else:
                    text = QtWidgets.QPlainTextEdit(section.text)
                    text.setReadOnly(True)
                    self.tabs.addTab(text, section.title)

        def _table_for_section(self, section: ResultDashboardSection) -> QtWidgets.QWidget:
            container = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout(container)
            table = QtWidgets.QTableWidget()
            columns = section.columns
            table.setColumnCount(len(columns))
            table.setHorizontalHeaderLabels([COLUMN_LABELS.get(col, col) for col in columns])
            table.setRowCount(len(section.rows))
            for r, row in enumerate(section.rows):
                for c, col in enumerate(columns):
                    item = QtWidgets.QTableWidgetItem(_format_cell(row.get(col, "")))
                    item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
                    table.setItem(r, c, item)
            table.resizeColumnsToContents()
            table.setAlternatingRowColors(True)
            table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
            layout.addWidget(table, 1)
            actions = QtWidgets.QHBoxLayout()
            copy_button = QtWidgets.QPushButton("TSVをコピー")
            copy_button.clicked.connect(lambda _checked=False, sec=section: QtWidgets.QApplication.clipboard().setText(sec.to_tsv()))
            actions.addWidget(copy_button)
            actions.addStretch(1)
            layout.addLayout(actions)
            return container

        def _copy_summary(self) -> None:
            QtWidgets.QApplication.clipboard().setText(self.model.to_markdown())

        def _export_bundle(self) -> None:
            directory = QtWidgets.QFileDialog.getExistingDirectory(self, "結果ダッシュボードの書き出し")
            if not directory:
                return
            root = Path(directory)
            for name, text in self.model.export_bundle().items():
                (root / name).write_text(text, encoding="utf-8")
            QtWidgets.QMessageBox.information(self, "結果ダッシュボードの書き出し", f"{len(self.model.export_bundle())} 個のファイルを書き出しました。")

else:
    ResultDashboardDialog = None  # type: ignore[assignment]
