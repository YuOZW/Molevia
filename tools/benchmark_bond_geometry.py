from __future__ import annotations

"""Benchmark Molevia's explicit bond-geometry native kernel and renderer route."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _float(value: object) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def run_subprocess_case(
    *,
    backend: str,
    disabled: bool,
    bond_count: int,
    warmups: int,
    repetitions: int,
) -> dict[str, object]:
    env = os.environ.copy()
    if disabled:
        env["MOLEVIA_DISABLE_NATIVE"] = "1"
        env.pop("MOLEVIA_REQUIRE_NATIVE", None)
    else:
        env.pop("MOLEVIA_DISABLE_NATIVE", None)
        env.pop("MOLEVIA_REQUIRE_NATIVE", None)
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--child",
        "--backend",
        backend,
        "--bond-count",
        str(int(bond_count)),
        "--warmups",
        str(int(warmups)),
        "--repetitions",
        str(int(repetitions)),
    ]
    completed = subprocess.run(
        command,
        cwd=str(PROJECT_ROOT),
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError:
        payload = {
            "available": False,
            "backend": backend,
            "reason": "child did not emit valid JSON",
            "stdout": completed.stdout[-4000:],
        }
    payload["child_return_code"] = int(completed.returncode)
    if completed.stderr:
        payload["stderr_tail"] = completed.stderr[-4000:]
    return payload


def run_benchmark_matrix(
    *,
    bond_count: int = 20_000,
    repetitions: int = 3,
    minimum_speedup: float = 5.0,
) -> dict[str, object]:
    cases = {
        "native_cold": run_subprocess_case(
            backend="native", disabled=False, bond_count=bond_count, warmups=0, repetitions=1
        ),
        "native_warm": run_subprocess_case(
            backend="native", disabled=False, bond_count=bond_count, warmups=1, repetitions=repetitions
        ),
        "python_fallback_cold": run_subprocess_case(
            backend="python_fallback", disabled=True, bond_count=bond_count, warmups=0, repetitions=1
        ),
        "python_fallback_warm": run_subprocess_case(
            backend="python_fallback", disabled=True, bond_count=bond_count, warmups=1, repetitions=repetitions
        ),
    }
    native_warm = _float(cases["native_warm"].get("seconds_median"))
    python_warm = _float(cases["python_fallback_warm"].get("seconds_median"))
    speedup = python_warm / native_warm if native_warm and python_warm and native_warm > 0.0 else None
    digests = {
        str(case.get("geometry_digest"))
        for case in cases.values()
        if bool(case.get("available")) and case.get("geometry_digest")
    }
    all_available = all(bool(case.get("available")) for case in cases.values())
    geometry_match = len(digests) <= 1 if all_available else False
    if not all_available:
        status = "unavailable"
    elif not geometry_match:
        status = "fail_geometry"
    elif speedup is None or speedup < float(minimum_speedup):
        status = "fail_speedup"
    else:
        status = "pass"
    return {
        "schema_version": 1,
        "benchmark": "native_explicit_bond_geometry",
        "bond_count": int(bond_count),
        "minimum_speedup": float(minimum_speedup),
        "cases": cases,
        "gate": {
            "status": status,
            "warm_speedup": speedup,
            "geometry_match": geometry_match,
            "native_executed": bool(
                ((cases["native_warm"].get("renderer_probe") or {}).get("call_stats") or {})
                .get("build_bond_geometry", {})
                .get("native", 0)
            ),
            "python_fallback_executed": bool(
                ((cases["python_fallback_warm"].get("renderer_probe") or {}).get("call_stats") or {})
                .get("build_bond_geometry", {})
                .get("fallback", 0)
            ),
        },
    }


def _print_human(payload: dict[str, Any]) -> None:
    print(f"benchmark: {payload['benchmark']}")
    print(f"bonds: {payload['bond_count']}")
    for name, case in payload["cases"].items():
        seconds = case.get("seconds_median")
        print(f"{name}: {seconds if seconds is not None else 'unavailable'} s")
    gate = payload["gate"]
    print(f"warm speedup: {gate.get('warm_speedup')}")
    print(f"geometry match: {gate.get('geometry_match')}")
    print(f"gate: {gate.get('status')}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bond-count", type=int, default=20_000)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--warmups", type=int, default=1, help=argparse.SUPPRESS)
    parser.add_argument("--minimum-speedup", type=float, default=5.0)
    parser.add_argument("--json-out", type=Path)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--require-native", action="store_true")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--backend", choices=("native", "python_fallback"), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.child:
        if not args.backend:
            parser.error("--backend is required with --child")
        from molecule_editor.native.bond_geometry_benchmark import run_backend_case

        payload = run_backend_case(
            backend=args.backend,
            bond_count=args.bond_count,
            warmups=args.warmups,
            repetitions=args.repetitions,
        )
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        return 0 if bool(payload.get("available")) else 2

    if not 10_000 <= int(args.bond_count) <= 50_000:
        parser.error("--bond-count must be between 10,000 and 50,000 for the release benchmark")
    payload = run_benchmark_matrix(
        bond_count=args.bond_count,
        repetitions=args.repetitions,
        minimum_speedup=args.minimum_speedup,
    )
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        _print_human(payload)
    status = str(payload["gate"].get("status"))
    if args.require_native and status == "unavailable":
        return 2
    return 0 if status == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
