from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read_doc(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_ux_target_documents_exist_and_name_reference_workflows() -> None:
    ux_targets = ROOT / "docs" / "developer" / "ux_targets.md"
    feature_matrix = ROOT / "docs" / "reference" / "feature_matrix.md"

    assert ux_targets.exists()
    assert feature_matrix.exists()

    combined = ux_targets.read_text(encoding="utf-8") + "\n" + feature_matrix.read_text(encoding="utf-8")
    for label in ["GaussView", "ChemCraft", "Mercury"]:
        assert label in combined


def test_feature_matrix_tracks_current_implementation_status_classes() -> None:
    text = _read_doc("docs/reference/feature_matrix.md")

    for status in ["Implemented", "Partial", "Interchange"]:
        assert status in text

    assert "FCHK" in text
    assert "GTO" in text
    assert "MO scalar-grid cache" in text
    assert "docs/developer/performance/mo_isosurface.md" in text
    assert "Provisional" not in text
    assert "Planned" not in text


def test_ux_targets_describe_current_exact_fchk_orbital_path() -> None:
    text = _read_doc("docs/developer/ux_targets.md")

    assert "FCHK" in text
    assert "Exact GTO scalar-grid evaluation" in text
    assert "bounded MO scalar-grid cache" in text
    assert "stale worker result" in text
    assert "Stage 6" not in text


def test_architecture_doc_mentions_current_extension_guardrails() -> None:
    text = _read_doc("docs/developer/architecture.md")

    assert "action_registry" in text
    assert "docs_manifest" in text
    assert "Architecture guardrails" in text or "architecture guard" in text.lower()
    assert "UX roadmap extension guard" not in text
