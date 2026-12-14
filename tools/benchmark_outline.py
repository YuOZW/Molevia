"""Compare completed camera frames with/without outlines in a real Molevia view."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _lattice(count):
    """Repeatable dense stress scene, including bonds and multiple depth layers."""
    from molecule_editor.core.models import Atom, Bond, Molecule

    n = max(1, round(count ** (1 / 3)))
    elements = ("O", "C", "C", "C", "N", "H", "H")
    atoms = [
        Atom(elements[i % len(elements)], 1.45 * (i % n), 1.42 * ((i // n) % n), 1.5 * (i // (n * n)) + 0.26 * (i % 2))
        for i in range(count)
    ]
    bonds = [Bond(i - 1, i) for i in range(count) if i % n]
    bonds.extend(Bond(i - n, i) for i in range(count) if (i // n) % n and i % 2)
    return Molecule("outline benchmark", "", atoms, bonds)


def _measure(view, app, pose, enabled, args):
    window = view.render_window
    view.set_outline_emphasis_enabled(enabled)
    if args.static:
        view._switch_to_static_atom_quality()
    else:
        view._on_interaction_started()
    try:
        camera = view.renderer.GetActiveCamera()
        camera.DeepCopy(pose)
        app.processEvents()
        times = []
        for frame in range(args.warmup + args.frames):
            start = perf_counter_ns()
            camera.Azimuth(2.0)
            view.renderer.ResetCameraClippingRange()
            window.Render()
            window.WaitForCompletion()
            elapsed = (perf_counter_ns() - start) / 1e6
            if frame >= args.warmup:
                times.append(elapsed)
        if enabled and (view._outline_temporarily_hidden or not view.atom_actor.GetVisibility()):
            raise RuntimeError("The requested outline is hidden. Use --static for legacy silhouettes.")
        if enabled and not (getattr(view.atom_actor, "molevia_gpu_outline", None) or view.atom_outline_actor is not None):
            raise RuntimeError("This scene has no active sphere outline.")
        return times
    finally:
        if not args.static:
            view._on_interaction_finished()
            view._switch_to_static_atom_quality()


def _benchmark(view, app, args):
    from vtkmodules.vtkCommonCore import vtkVersion
    from vtkmodules.vtkRenderingCore import vtkCamera

    if args.atoms:
        molecule = _lattice(args.atoms)
    else:
        from molecule_editor.core.molecule_io import read_xyz

        molecule = read_xyz(str(args.xyz or ROOT / "tests/fixtures/structures/large_organic.xyz"))
    view.set_axes_visible(False)
    view.set_molecule(molecule)
    if args.full_quality:
        view.set_large_scene_full_quality(True)
    app.processEvents()
    window = view.render_window
    window.Render()
    if args.uncapped:
        window.MakeCurrent()
        if not window.SetSwapControl(0):
            raise RuntimeError("This window does not support disabling vertical sync.")
    renderer = next((s for s in window.ReportCapabilities().splitlines() if "OpenGL renderer string" in s), "")
    scene = dict(
        atoms=len(molecule.atoms), bonds=len(molecule.bonds), size=window.GetSize(), vtk=vtkVersion.GetVTKVersion(),
        renderer=renderer, platform=app.platformName(), uncapped=args.uncapped, static=args.static,
        frames=args.frames, warmup=args.warmup, repeats=args.repeats, full_quality=args.full_quality,
    )
    print(json.dumps(scene), flush=True)
    pose = vtkCamera()
    pose.DeepCopy(view.renderer.GetActiveCamera())
    pose.Azimuth(23)
    pose.Elevation(12)
    pose.OrthogonalizeViewUp()
    results = []
    for mode in args.modes:
        view.set_display_mode(mode)
        samples = {False: [], True: []}
        for trial in range(args.repeats):
            for enabled in (True, False) if trial % 2 else (False, True):
                samples[enabled].extend(_measure(view, app, pose, enabled, args))
        for enabled, times in samples.items():
            bonds = "none"
            if view.bond_actors:
                bonds = "tubes" if view.bond_geometry_use_tubes else "lines"
            row = dict(
                mode=mode, outline=enabled, preview=view._large_scene_lod_policy.enabled, bond_rendering=bonds,
                frames=len(times), fps=round(1000 / statistics.mean(times), 2),
                median_ms=round(statistics.median(times), 3),
                p95_ms=round(statistics.quantiles(times, n=100, method="inclusive")[94], 3),
            )
            print(json.dumps(row), flush=True)
            results.append({**row, "frame_ms": times})
    if args.json_out:
        args.json_out.write_text(json.dumps({"scene": scene, "results": results}, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--xyz", type=Path, help="XYZ structure (default: small repository fixture)")
    source.add_argument("--atoms", type=int, help="render a synthetic lattice of this many atoms")
    modes = ("Ball-and-stick", "CPK", "VDW")
    parser.add_argument("--modes", choices=modes, nargs="+", default=modes)
    parser.add_argument("--size", type=int, nargs=2, default=(1280, 900), metavar=("WIDTH", "HEIGHT"))
    parser.add_argument("--frames", type=int, default=120)
    parser.add_argument("--warmup", type=int, default=12)
    parser.add_argument("--repeats", type=int, default=4)
    parser.add_argument("--static", action="store_true", help="move the camera at full static quality")
    parser.add_argument("--full-quality", action="store_true", help="bypass the large-scene preview")
    parser.add_argument("--uncapped", action="store_true", help="disable vertical sync for this test window")
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()
    if min(*args.size, args.repeats, args.warmup) < 1 or args.frames < 2 or (args.atoms is not None and args.atoms < 1):
        parser.error("Use positive counts, dimensions and warmup, and at least two frames.")

    from PySide6 import QtTest, QtWidgets

    from molecule_editor.gui.molecule_view import VTKMoleculeView

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    view = VTKMoleculeView()
    view.resize(*args.size)
    view.show()
    try:
        if not QtTest.QTest.qWaitForWindowExposed(view):
            raise RuntimeError("A visible Qt desktop is required.")
        _benchmark(view, app, args)
    finally:
        view.close()
        app.processEvents()


if __name__ == "__main__":
    main()
