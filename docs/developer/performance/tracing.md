# Performance and UX tracing

Molevia provides opt-in tracing for general performance spans, startup, and user-visible responsiveness. Tracing is disabled during normal runs.

## General performance trace

Enable:

```powershell
$env:MOLEVIA_PERF_TRACE="1"
$env:MOLEVIA_PERF_TRACE_DIR="C:\temp\molevia_perf_traces"
python main.py
```

Optional threshold:

```powershell
$env:MOLEVIA_PERF_SLOW_SPAN_MS="50"
```

Each session contains JSONL/CSV event data, aggregate summaries, and environment metadata. If no trace directory is supplied, Molevia uses its default trace-root behavior.

Analyze a session directory, ZIP, or `events.jsonl` file with:

```powershell
python tools/analyze_perf_trace.py TRACE --out perf_report.md --csv-out perf_summary.csv
```

Use `tools/package_perf_trace.py` to package a session for handoff.

## UX responsiveness trace

Enable semantic responsiveness measurement with:

```powershell
$env:MOLEVIA_UX_TRACE="1"
$env:MOLEVIA_PERF_TRACE_DIR="C:\temp\molevia_ux_trace"
$env:MOLEVIA_UX_EVENT_SLOW_MS="50"
python main.py
```

UX tracing distinguishes discrete input, continuous gestures, commit-after-burst work, user-wait intervals and background work. Continuous gestures should be judged using frame/visual-commit behavior rather than total gesture duration, and modal/menu wait should not be treated as application processing latency.

Current tools:

```powershell
python tools/check_ux_trace_quality.py TRACE --out trace_quality.md
python tools/analyze_ux_trace.py TRACE --out ux_report.md --plan-out ux_plan.md
python tools/check_ux_responsiveness.py TRACE --profile balanced --out acceptance.md
```

`check_ux_trace_quality.py` verifies that a trace is suitable for bottleneck analysis before performance conclusions are drawn.

## Startup trace

Startup-specific timing is documented separately in `docs/developer/performance/startup.md`. It uses `MOLEVIA_STARTUP_TRACE` and the startup profiler tools instead of the general UI responsiveness schema.

## Important span families

The exact span set evolves with the implementation, but current tracing includes major families for:

- file/document reading and parser stages,
- tree activation and molecule switching,
- scene rebuild/render and camera callbacks,
- crystal overlay construction,
- Gaussian/FCHK/CIF lazy work,
- MO cache, grid generation, VTK conversion, isosurface extraction and actor commit,
- semantic GUI input and user-wait attribution.

For MO-specific spans see `docs/developer/performance/mo_isosurface.md`.

## Measurement rules

- Compare the same file/workflow/settings when evaluating before/after traces.
- Separate cold import/startup from warm interaction/cache behavior.
- Do not rank user wait or gesture duration as processing latency.
- Prefer deterministic counters/cache-hit assertions for automated regression and keep hardware-sensitive speed ratios in benchmark reports.
- Keep tracing overhead close to zero when tracing is disabled.

Historical trace-schema implementation details are outside the current performance guide.
