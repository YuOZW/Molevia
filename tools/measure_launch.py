"""Time the Windows main.py path in fresh Python processes, including first paint.

Run with the same Python as the file association. The test windows close
automatically. Only the supplied local files are opened. No resident process,
user preferences, file association changes or external telemetry are needed.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]

# Keep the measured child free of the parent CLI/statistics imports. The wrapper
# observes the normal startup dispatch and leaves scheduling, parsing, rendering
# and shutdown to Molevia. perf_counter uses a common clock across processes.
_CHILD = r"""
import sys, time, os
start = float(sys.argv.pop(1))
sys.argv[0] = os.path.abspath("main.py")
sys.path.insert(0, os.getcwd())
def ms():
    return round((time.perf_counter() - start) * 1000, 2)
data = {"python_ms": ms()}
from molecule_editor import app
data["app_import_ms"] = ms()
import json
from PySide6 import QtCore, QtWidgets
original = app.queue_startup_open_paths
resolve = app._resolve_main_window_class

def timed_resolve():
    data["qt_ready_ms"] = ms()
    cls = resolve()
    data["window_import_ms"] = ms()
    return cls

def observe(win, argv, *args, **kwargs):
    data["shown_ms"] = ms()
    data["numpy_at_show"] = "numpy" in sys.modules
    data["vtk_at_show"] = "vtkmodules" in sys.modules
    want_file = len(argv) > 1
    def attach(view):
        data.setdefault("viewport_ms", ms())
        def rendered(obj, event):
            mol = view.molecule
            if (mol is not None and mol.atoms and view.isVisible()
                    and view.atom_actor is not None and view.atom_actor.GetVisibility()
                    and view.renderer.VisibleActorCount() > 0):
                data.setdefault("render_ms", ms())
                data["atoms"] = len(mol.atoms)
                data["bonds"] = len(mol.bonds)
        view.render_window.AddObserver("EndEvent", rendered)
    win.view.view_initialized.connect(attach)
    if win.view.is_initialized:
        attach(win.view.concrete_view)
    timer = QtCore.QTimer(win)
    timer.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
    previous = ms()
    def poll():
        nonlocal previous
        now = ms()
        data["max_event_gap_ms"] = max(data.get("max_event_gap_ms", 0), round(now - previous, 2))
        previous = now
        if isinstance(QtWidgets.QApplication.activeModalWidget(), QtWidgets.QMessageBox):
            print("Molevia displayed a modal dialog during file loading", file=sys.stderr, flush=True)
            QtWidgets.QApplication.exit(2)
            return
        if not (win.isVisible() and win.windowHandle().isExposed() and win.open_action.isEnabled()):
            return
        if want_file and ("render_ms" not in data or win._file_loading_active or win._file_loader.is_running()
                          or getattr(win, "_pending_file_open_post_visible_stages", None)):
            return
        data.setdefault("ready_ms", now)
        # Observe the old 75 ms idle prewarm too, without counting the
        # observation interval as startup latency.
        if not want_file and now - data["ready_ms"] < 250:
            return
        timer.stop()
        data["numpy_loaded"] = "numpy" in sys.modules
        data["vtk_loaded"] = "vtkmodules" in sys.modules
        data["version"] = app.APP_VERSION_LABEL
        data["prewarm_policy"] = win._vtk_prewarm_controller.policy
        print("MOLEVIA_RESULT " + json.dumps(data), flush=True)
        win.close()
        QtWidgets.QApplication.quit()
    timer.timeout.connect(poll)
    timer.start(5)
    return original(win, argv, *args, **kwargs)

app._resolve_main_window_class = timed_resolve
app.queue_startup_open_paths = observe
with open(sys.argv[0], "rb") as source:
    program = compile(source.read(), sys.argv[0], "exec")
exec(program)
"""

_IMPORTS = r"""
import os, sys
sys.path.insert(0, os.getcwd())
from time import perf_counter
t0 = perf_counter()
from PySide6 import QtCore, QtGui, QtWidgets
t1 = perf_counter()
import numpy
t2 = perf_counter()
from molecule_editor import vtk_minimal
t3 = perf_counter()
from vtkmodules.vtkCommonCore import vtkVersion
import json
print(json.dumps({
    "qt_ms": round((t1 - t0) * 1000, 2),
    "numpy_ms": round((t2 - t1) * 1000, 2),
    "vtk_after_numpy_ms": round((t3 - t2) * 1000, 2),
    "pyside_version": QtCore.__version__,
    "numpy_version": numpy.__version__,
    "vtk_version": vtkVersion.GetVTKVersion(),
}))
"""


def _launch_environment(temp: Path, *, current_settings: bool) -> dict[str, str]:
    """Let the child save its state only to a disposable copy."""
    env = dict(os.environ, APPDATA=str(temp), LOCALAPPDATA=str(temp), PYTHONIOENCODING="utf-8")
    for key in ("APP_SETTINGS", "PREFERENCES", "UI_STATE"):
        env[f"MOLEVIA_{key}_PATH"] = str(temp / f"{key}.json")
    if current_settings:
        # Read the same path overrides and fallbacks as normal startup.
        from molecule_editor.config.constants import DEFAULT_APP_SETTINGS_PATH
        from molecule_editor.config.preferences_store import default_preferences_path
        from molecule_editor.config.ui_state import default_ui_state_path

        for key, src in (("APP_SETTINGS", DEFAULT_APP_SETTINGS_PATH),
                         ("PREFERENCES", default_preferences_path()), ("UI_STATE", default_ui_state_path())):
            if src.is_file():
                shutil.copyfile(src, env[f"MOLEVIA_{key}_PATH"])
    for key in ("MOLEVIA_LAUNCHER_PATH", "MOLEVIA_DISABLE_VTK_RENDER", "QT_QPA_PLATFORM"):
        env.pop(key, None)
    return env


def measure_once(root: Path, path: Path | None, timeout: float, *, current_settings: bool = False) -> dict:
    with tempfile.TemporaryDirectory(prefix="molevia-launch-") as temp:
        env = _launch_environment(Path(temp), current_settings=current_settings)
        command = [sys.executable, "-c", _CHILD, str(time.perf_counter())]
        if path is not None:
            command.append(str(path))
        proc = subprocess.run(
            command, cwd=root, env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
        )
        lines = [line for line in proc.stdout.splitlines() if line.startswith("MOLEVIA_RESULT ")]
        if proc.returncode or not lines:
            raise RuntimeError(f"Startup failed ({proc.returncode}). {proc.stderr[-1200:]}")
        return json.loads(lines[-1].split(" ", 1)[1])


def summarize(rows: list[dict]) -> dict:
    """Keep the first process separate from the following filesystem-cache runs."""
    repeats = rows[1:] or rows
    return {
        "first_ms": rows[0]["ready_ms"],
        "median_ms": round(statistics.median(r["ready_ms"] for r in repeats), 2),
        "max_ms": max(r["ready_ms"] for r in rows),
        "within_1s": sum(r["ready_ms"] <= 1000 for r in rows),
        "runs": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="One separate launch per file. Default: water.xyz")
    parser.add_argument("--root", type=Path, default=ROOT, help="Source directory containing main.py")
    parser.add_argument("--repeat", type=int, default=4, help="Total runs per case including first (default 4)")
    parser.add_argument("--timeout", type=float, default=60, help="Seconds per launch")
    parser.add_argument("--json", type=Path, help="Optional local results file")
    parser.add_argument("--imports", action="store_true", help="Time Qt, NumPy and VTK separately after the launches")
    parser.add_argument("--current-settings", action="store_true", help="Run with temporary copies of your settings")
    parser.add_argument("--file-first", action="store_true", help="Measure the first file before any empty window")
    args = parser.parse_args()
    root = args.root.resolve()
    if args.repeat < 1 or not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--repeat and --timeout must be positive")
    if not (root / "main.py").is_file():
        parser.error("Choose a Molevia directory containing main.py")
    files = [p.resolve() for p in args.files] or [root / "sample_project" / "others" / "water.xyz"]
    if any(not p.is_file() for p in files):
        parser.error("A selected sample file is missing")
    if args.json and args.json.resolve() in [*files, root / "main.py"]:
        parser.error("Do not use an input file for the report")
    if args.current_settings:
        sys.path.insert(0, str(root))
    groups = {case: [] for case in ([*files, None] if args.file_first else [None, *files])}
    for i in range(args.repeat):
        for path, rows in groups.items():
            case = path.name if path else "empty"
            try:
                row = measure_once(root, path, args.timeout, current_settings=args.current_settings)
            except subprocess.TimeoutExpired:
                print(f"{case} did not reach a usable window within {args.timeout:g} s", file=sys.stderr)
                return 1
            except RuntimeError as exc:
                print(f"{case} failed: {exc}", file=sys.stderr)
                return 1
            rows.append(row)
            print(f"{case} [{i+1}/{args.repeat}]  window {row['shown_ms']:.2f} ms"
                  f"  ready {row['ready_ms']:.2f} ms", flush=True)
    report = {"python": sys.version.split()[0], "current_settings": args.current_settings, "cases": []}
    for path, rows in groups.items():
        summary = summarize(rows)
        case = path.name if path else "empty"
        report["cases"].append({"case": case, **summary})
        print(f"{case}  first {summary['first_ms']:.2f} ms  median {summary['median_ms']:.2f} ms"
              f"  max {summary['max_ms']:.2f} ms  <=1s {summary['within_1s']}/{args.repeat}")
        if path is None:
            print(f"Startup policy {rows[0]['prewarm_policy']}, largest event loop gap after show"
                  f" {max(r['max_event_gap_ms'] for r in rows):.0f} ms")
    status = 0
    if args.imports:
        # A separate process *after* the measurements, so these imports cannot
        # warm the libraries before the first measured window.
        try:
            output = subprocess.check_output([sys.executable, "-c", _IMPORTS], cwd=root, timeout=args.timeout)
            report["separate_imports"] = json.loads(output.splitlines()[-1])
            print(report["separate_imports"])
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError, ValueError, IndexError):
            print("The independent import probe failed", file=sys.stderr)
            status = 1
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
