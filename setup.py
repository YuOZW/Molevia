from __future__ import annotations

import os
import sys
import tempfile
import shutil
import subprocess
import tomllib
from pathlib import Path

from setuptools import Extension, setup
from setuptools.command.build_ext import build_ext
from setuptools.command.build_py import build_py
try:
    # Setuptools 82+ no longer exposes build_scripts from setuptools.command.
    from setuptools.command.build_scripts import build_scripts
except ModuleNotFoundError:  # setuptools >= 82
    try:
        # Import through the distutils compatibility shim installed by
        # setuptools.  This also works on Python versions where stdlib
        # distutils has been removed.
        from distutils.command.build_scripts import build_scripts
    except ModuleNotFoundError:  # defensive fallback for unusual embedders
        from setuptools._distutils.command.build_scripts import build_scripts
from setuptools.command.egg_info import egg_info

try:
    import numpy as _np
except Exception as exc:  # pragma: no cover
    raise RuntimeError("NumPy is required to build Molevia native extensions") from exc

ROOT = Path(__file__).parent


def _sync_packaged_help() -> None:
    manifest_path = ROOT / "docs" / "docs_manifest.toml"
    if not manifest_path.is_file():
        return
    data = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
    packaging = data.get("packaging", {})
    paths = packaging.get("runtime_help", []) if isinstance(packaging, dict) else []
    destination = ROOT / "molecule_editor" / "docs"
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True, exist_ok=True)
    for relative in paths:
        relative = str(relative)
        source = ROOT / "docs" / relative
        if not source.is_file():
            raise RuntimeError(f"Missing canonical runtime Help document: {source}")
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


class SyncDocsEggInfo(egg_info):
    def run(self) -> None:
        _sync_packaged_help()
        super().run()


class SyncDocsBuildPy(build_py):
    def run(self) -> None:
        _sync_packaged_help()
        super().run()


def _env_truthy(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}



class MoleviaBuildScripts(build_scripts):
    """Build the native Windows launcher directly into wheel's scripts area."""

    def run(self) -> None:
        if sys.platform != "win32":
            return
        build_dir = Path(self.build_dir)
        build_dir.mkdir(parents=True, exist_ok=True)
        output = build_dir / "Molevia.exe"
        print("Molevia wheel build: compiling native Scripts/Molevia.exe launcher")
        command = [
            sys.executable,
            str(ROOT / "tools" / "build_winpython_launcher.py"),
            "--output",
            str(output),
        ]
        subprocess.run(command, cwd=str(ROOT), check=True)
        self.outfiles = [str(output)]

    def get_outputs(self) -> list[str]:
        return list(getattr(self, "outfiles", []))


class OptionalOpenMPBuildExt(build_ext):
    """Enable OpenMP when the active compiler can compile and link it.

    Molevia's native extension remains buildable without OpenMP. Set
    MOLEVIA_DISABLE_OPENMP_BUILD=1 to force the sequential native build.
    """

    def _openmp_flags(self) -> tuple[list[str], list[str]]:
        compiler_type = getattr(self.compiler, "compiler_type", "")
        if compiler_type == "msvc":
            return ["/openmp"], []
        if compiler_type == "unix" and sys.platform != "darwin":
            return ["-fopenmp"], ["-fopenmp"]
        return [], []

    def _supports_openmp(self, compile_flags: list[str], link_flags: list[str]) -> bool:
        if not compile_flags:
            return False
        with tempfile.TemporaryDirectory(prefix="molevia_openmp_probe_") as tmp:
            source = Path(tmp) / "openmp_probe.cpp"
            source.write_text(
                "#include <omp.h>\n"
                "int main() { return omp_get_max_threads() < 1; }\n",
                encoding="utf-8",
            )
            try:
                objects = self.compiler.compile(
                    [str(source)],
                    output_dir=tmp,
                    extra_postargs=compile_flags,
                )
                self.compiler.link_executable(
                    objects,
                    str(Path(tmp) / "openmp_probe"),
                    extra_postargs=link_flags,
                )
            except Exception:
                return False
        return True

    def build_extensions(self) -> None:
        if not _env_truthy("MOLEVIA_DISABLE_OPENMP_BUILD"):
            compile_flags, link_flags = self._openmp_flags()
            if self._supports_openmp(compile_flags, link_flags):
                for ext in self.extensions:
                    ext.extra_compile_args = list(ext.extra_compile_args or []) + compile_flags
                    ext.extra_link_args = list(ext.extra_link_args or []) + link_flags
                    ext.define_macros = list(ext.define_macros or []) + [("MOLEVIA_USE_OPENMP", "1")]
                print("Molevia native build: OpenMP enabled")
            else:
                print("Molevia native build: OpenMP unavailable; building sequential native kernels")
        else:
            print("Molevia native build: OpenMP disabled by MOLEVIA_DISABLE_OPENMP_BUILD")
        super().build_extensions()


native_ext = Extension(
    "molecule_editor._molevia_native",
    sources=[
        "native/bindings.cpp",
        "native/native_info.cpp",
        "native/esp_kernels.cpp",
        "native/gto_kernels.cpp",
        "native/crystal_graph_kernels.cpp",
        "native/molecule_bond_kernels.cpp",
        "native/bond_geometry_kernels.cpp",
        "native/crystal_symmetry_kernels.cpp",
        "native/crystal_contact_kernels.cpp",
        "native/quick_clean_kernels.cpp",
    ],
    include_dirs=[_np.get_include()],
    language="c++",
    extra_compile_args=["/std:c++17"] if sys.platform == "win32" else ["-std=c++17", "-O3"],
)

setup(
    ext_modules=[native_ext],
    scripts=["launcher/windows/MoleviaLauncher.cpp"] if sys.platform == "win32" else [],
    cmdclass={
        "build_ext": OptionalOpenMPBuildExt,
        "build_scripts": MoleviaBuildScripts,
        "egg_info": SyncDocsEggInfo,
        "build_py": SyncDocsBuildPy,
    },
)
