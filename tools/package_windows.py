from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from molecule_editor.core.distribution import build_windows_distribution_plan, write_windows_launcher


def main() -> None:
    parser = argparse.ArgumentParser(description="Create an optional Molevia Windows packaging plan.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--out-dir", type=Path, default=Path("dist/windows"))
    parser.add_argument("--python", default="python", help="Python executable used in generated commands")
    parser.add_argument("--winpython-root", type=Path, default=None)
    parser.add_argument("--include-xtb-vendor", action="store_true")
    parser.add_argument("--create-shortcuts", action="store_true")
    parser.add_argument("--write-files", action="store_true", help="Write plan JSON/PowerShell/launcher files instead of only printing")
    args = parser.parse_args()

    plan = build_windows_distribution_plan(
        args.root,
        args.out_dir,
        python_executable=args.python,
        winpython_root=args.winpython_root,
        include_xtb_vendor=args.include_xtb_vendor,
        create_shortcuts=args.create_shortcuts,
    )

    if args.write_files:
        out_dir = args.out_dir.resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "windows_distribution_plan.json").write_text(json.dumps(plan.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (out_dir / "package_windows_plan.ps1").write_text(plan.powershell_script(), encoding="utf-8")
        (out_dir / "run_molevia.bat").write_text(write_windows_launcher(out_dir, python_executable=args.python, project_root=args.root), encoding="utf-8")
        print(f"wrote: {out_dir}")
    else:
        print(json.dumps(plan.to_dict(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
