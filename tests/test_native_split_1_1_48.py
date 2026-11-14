from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


EXPECTED_NATIVE_SOURCES = {
    "native/bindings.cpp",
    "native/native_common.hpp",
    "native/native_info.cpp",
    "native/esp_kernels.cpp",
    "native/gto_kernels.cpp",
    "native/crystal_graph_kernels.cpp",
    "native/crystal_symmetry_kernels.cpp",
    "native/crystal_contact_kernels.cpp",
    "native/quick_clean_kernels.cpp",
}


def test_native_cpp_sources_are_split_by_kernel_area() -> None:
    for rel in EXPECTED_NATIVE_SOURCES:
        assert (ROOT / rel).is_file(), rel

    setup_text = (ROOT / "setup.py").read_text(encoding="utf-8")
    for rel in sorted(EXPECTED_NATIVE_SOURCES - {"native/native_common.hpp"}):
        assert rel in setup_text
    assert 'sources=["native/molevia_native.cpp"]' not in setup_text


def test_native_bindings_register_all_declared_kernel_groups() -> None:
    from molecule_editor.native.kernels import ALL_NATIVE_KERNELS, NATIVE_KERNEL_GROUPS

    assert NATIVE_KERNEL_GROUPS["esp"] == ("esp_point_charges", "esp_point_charges_grid")
    bindings = (ROOT / "native" / "bindings.cpp").read_text(encoding="utf-8")
    info = (ROOT / "native" / "native_info.cpp").read_text(encoding="utf-8")
    header = (ROOT / "native" / "native_common.hpp").read_text(encoding="utf-8")
    for kernel in ALL_NATIVE_KERNELS:
        assert f'"{kernel}"' in bindings
        assert f'"{kernel}"' in info
        assert f"PyObject* {kernel}" in header


def test_native_legacy_source_file_is_only_a_compatibility_anchor() -> None:
    legacy = (ROOT / "native" / "molevia_native.cpp").read_text(encoding="utf-8")
    assert "split in alpha 1.1.48" in legacy
    assert "PyInit__molevia_native" not in legacy
