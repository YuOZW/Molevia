from __future__ import annotations

from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.result_dashboard import result_dashboard_model_from_molecule, raw_log_jump_targets_for_molecule


def _gaussian_result_molecule() -> Molecule:
    return Molecule(
        "water opt",
        "water.log",
        [Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 0.96), Atom("H", 0.0, 0.75, -0.30)],
        source_format="gaussian_log",
        read_only=True,
        metadata={
            "document_kind": "calculation",
            "program_id": "gaussian",
            "file_path": "water.log",
            "job_index": 1,
            "job_type": "構造最適化",
            "job_title": "water opt",
            "route_text": "#p B3LYP/6-31G(d) Opt Freq",
            "charge_multiplicity": (0, 1),
            "optimization_step": 2,
            "job_step_count": 2,
            "latest_energy_hartree": -76.1001,
            "step_summary": "Final structure summary text",
            "job_summary": "Route, charge and convergence summary",
            "scf_history": [
                {"step": 1, "energy": -76.0, "cycles": 7, "method": "B3LYP", "line_index": 100},
                {"step": 2, "energy": -76.1001, "cycles": 6, "method": "B3LYP", "line_index": 220},
            ],
            "optimization_history": [
                {
                    "step": 1,
                    "line_index": 150,
                    "thresholds": [
                        {"name": "Maximum Force", "value": 0.002, "threshold": 0.00045, "ok": False},
                        {"name": "RMS Force", "value": 0.0003, "threshold": 0.0003, "ok": True},
                    ],
                    "predicted_change": -0.01,
                    "message": "Optimization continuing",
                },
                {
                    "step": 2,
                    "line_index": 260,
                    "thresholds": [
                        {"name": "Maximum Force", "value": 0.0002, "threshold": 0.00045, "ok": True},
                    ],
                    "predicted_change": -0.00001,
                    "message": "Optimization completed",
                },
            ],
            "gaussian_messages": [
                {"line_index": 310, "severity": "warning", "text": "Warning -- low precision"},
                {"line_index": 400, "severity": "error", "text": "Error termination request in test"},
            ],
            "frequencies": [{"index": 1, "frequency": 1600.0, "ir_intensity": 10.0}],
            "calculation_result": {
                "program_id": "gaussian",
                "program": "Gaussian",
                "source_path": "water.log",
                "title": "water opt",
                "method": "B3LYP",
                "basis": "6-31G(d)",
                "charge": 0,
                "multiplicity": 1,
                "energies": [
                    {"step": 1, "energy_hartree": -76.0, "label": "SCF"},
                    {"step": 2, "energy_hartree": -76.1001, "label": "SCF"},
                ],
            },
            "calculation_overview": {
                "program_id": "gaussian",
                "program": "Gaussian",
                "source_path": "water.log",
                "job_count": 1,
            },
        },
    )


def test_1_1_82_result_dashboard_has_v1_sections() -> None:
    model = result_dashboard_model_from_molecule(_gaussian_result_molecule())
    expected = {
        "結果ツリー",
        "最適化ステップ",
        "エネルギーテーブル",
        "収束テーブル",
        "最終構造",
        "警告／エラー",
        "Route／入力",
        "生ログ参照位置",
    }
    assert expected.issubset({section.title for section in model.sections})
    assert model.section("Energy table").rows[-1]["energy_hartree"] == -76.1001
    assert model.section("Convergence table").rows[0]["item"] == "Maximum Force"
    assert "#p B3LYP" in model.section("Route / input").text
    assert "最終構造" in model.to_markdown()


def test_1_1_82_raw_log_jump_helper_uses_line_numbers() -> None:
    jumps = raw_log_jump_targets_for_molecule(_gaussian_result_molecule())
    assert jumps
    assert jumps[0].line_number == 101
    assert any(j.section == "警告／エラー" and j.line_number == 401 for j in jumps)
    model = result_dashboard_model_from_molecule(_gaussian_result_molecule())
    raw_rows = model.section("Raw log jumps").rows
    assert any(row["line_number"] == 311 for row in raw_rows)
