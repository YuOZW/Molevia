from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_gui_regression_checklist_covers_stage20_workflows() -> None:
    text = (ROOT / "docs/developer/gui_regression_checklist.md").read_text(encoding="utf-8")
    required = [
        "Windows",
        "Gaussian remote",
        "Job Dashboard",
        "xTB",
        "PSI4",
        "LAMMPS",
        "Cube/ESP",
        "Interaction dock",
        "high-resolution image",
    ]
    for phrase in required:
        assert phrase in text
