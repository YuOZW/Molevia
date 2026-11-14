from __future__ import annotations

from molecule_editor.core.program_capabilities import ProgramCapabilities, ProgramSupportLevel, normalize_extension, normalize_extensions


def test_normalize_extensions() -> None:
    assert normalize_extension("gjf") == ".gjf"
    assert normalize_extension(".OUT") == ".out"
    assert normalize_extensions(["gjf", ".gjf", "out"]) == (".gjf", ".out")


def test_program_capabilities_extension_union() -> None:
    cap = ProgramCapabilities(
        program_id="demo",
        display_name="Demo",
        support_level=ProgramSupportLevel.OFFICIAL,
        input_extensions=(".in",),
        output_extensions=(".out",),
        auxiliary_extensions=(".chk", ".out"),
    )
    assert cap.all_extensions == (".in", ".out", ".chk")
    assert cap.has_extension("OUT") is True
    assert cap.is_official is True
